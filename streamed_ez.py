import tkinter as tk
from tkinter import ttk, messagebox, simpledialog
import requests
import subprocess
import threading
import datetime
import webbrowser
import sys
import os
import platform
import shutil
import json
import io
import queue

try:
    from PIL import Image, ImageTk
    HAS_PILLOW = True
except ImportError:
    HAS_PILLOW = False
    print("Pillow library not found. Posters will not be displayed. (pip install Pillow)")

# --- Configuration ---
API_SERVERS = [
    "http://streamedez.hidenmc.com:24670",
    "http://june.hidencloud.com:24670",
    "http://fi7.bot-hosting.net:22382"
]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0.0.0 Safari/537.36",
    "Referer": "https://embedsports.top/",
    "Origin": "https://embedsports.top"
}

# --- OS Specific Configuration ---
IS_WINDOWS = platform.system() == "Windows"

def find_player():
    """Attempts to find a suitable player executable."""
    if shutil.which("mpv"): return "mpv"
    if shutil.which("vlc"): return "vlc"
    
    if IS_WINDOWS:
        common_paths = [
            r"C:\Program Files\VideoLAN\VLC\vlc.exe",
            r"C:\Program Files (x86)\VideoLAN\VLC\vlc.exe",
            r"C:\Program Files\mpv\mpv.exe"
        ]
        for path in common_paths:
            if os.path.exists(path):
                return path 
                
    return "mpv"

PLAYER_CMD = find_player()
CONFIG_FILE = "config.json"

# Default configuration structure
DEFAULT_CONFIG = {
    "hide_ended_games": False,
    "hide_console": True
}

class StreamedEZApp:
    def __init__(self, root):
        self.root = root
        self.root.title(f"StreamedEZ Desktop ({'Windows' if IS_WINDOWS else 'Linux'})")
        self.root.geometry("1000x700")
        
        # Load Config
        self.config = self.load_config()
        
        # Data storage
        self.all_data = {}
        self.current_sport_matches = []
        self.current_category_name = ""
        
        # Image Caching & Queue
        self.poster_cache = {}
        self.img_load_queue = queue.Queue()
        
        # Window tracking
        self.stream_window = None
        self.raw_data_window = None

        # Start Image Worker
        if HAS_PILLOW:
            threading.Thread(target=self.image_worker, daemon=True).start()

        # --- GUI Layout ---
        
        # Top Bar
        self.top_frame = ttk.Frame(root, padding="5")
        self.top_frame.pack(fill=tk.X)
        
        self.refresh_btn = ttk.Button(self.top_frame, text="Refresh Data", command=self.refresh_data)
        self.refresh_btn.pack(side=tk.LEFT)
        
        # Checkboxes
        self.hide_ended_var = tk.BooleanVar(value=self.config.get("hide_ended_games", False))
        self.hide_ended_chk = ttk.Checkbutton(
            self.top_frame, 
            text="Hide Ended Games (>4h)", 
            variable=self.hide_ended_var, 
            command=self.on_hide_ended_toggle
        )
        self.hide_ended_chk.pack(side=tk.LEFT, padx=10)

        self.hide_console_var = tk.BooleanVar(value=self.config.get("hide_console", True))
        self.hide_console_chk = ttk.Checkbutton(
            self.top_frame, 
            text="Hide Console", 
            variable=self.hide_console_var, 
            command=self.save_config
        )
        self.hide_console_chk.pack(side=tk.LEFT, padx=10)
        
        self.status_label = ttk.Label(self.top_frame, text=f"Ready. Using player: {PLAYER_CMD}")
        self.status_label.pack(side=tk.LEFT, padx=10)

        # Main Content Area
        self.paned_window = ttk.PanedWindow(root, orient=tk.HORIZONTAL)
        self.paned_window.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)

        # Sidebar
        self.sidebar_frame = ttk.LabelFrame(self.paned_window, text="Sports", padding="5")
        self.paned_window.add(self.sidebar_frame, weight=1)
        
        self.sports_listbox = tk.Listbox(self.sidebar_frame, font=("Arial", 11))
        self.sports_listbox.pack(fill=tk.BOTH, expand=True)
        self.sports_listbox.bind("<<ListboxSelect>>", self.on_sport_selected)
        self.sports_listbox.bind("<Button-3>", self.on_sport_right_click)

        # Matches Area
        self.matches_frame = ttk.LabelFrame(self.paned_window, text="Matches", padding="5")
        self.paned_window.add(self.matches_frame, weight=4)

        # Configure Style for Taller Rows
        style = ttk.Style()
        style.configure("Treeview", rowheight=40)

        # Treeview Setup
        columns = ("time", "match", "league")
        self.matches_tree = ttk.Treeview(self.matches_frame, columns=columns, show="tree headings", selectmode="browse")
        
        # Configure #0 column for Image (Wider: 70px)
        self.matches_tree.heading("#0", text="")
        self.matches_tree.column("#0", width=70, anchor="center", stretch=False)
        
        self.matches_tree.heading("time", text="Time")
        self.matches_tree.heading("match", text="Match")
        self.matches_tree.heading("league", text="Sport") 
        
        self.matches_tree.column("time", width=100, anchor="center")
        self.matches_tree.column("match", width=500)
        self.matches_tree.column("league", width=150, anchor="center")
        
        scrollbar = ttk.Scrollbar(self.matches_frame, orient=tk.VERTICAL, command=self.matches_tree.yview)
        self.matches_tree.configure(yscrollcommand=scrollbar.set)
        
        self.matches_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        
        self.matches_tree.bind("<Double-1>", self.on_match_double_click)
        self.matches_tree.bind("<Button-3>", self.on_right_click)

        self.root.after(100, self.refresh_data)

    def load_config(self):
        if not os.path.exists(CONFIG_FILE):
            try:
                with open(CONFIG_FILE, 'w') as f:
                    json.dump(DEFAULT_CONFIG, f, indent=4)
                return DEFAULT_CONFIG
            except Exception as e:
                print(f"Error creating config: {e}")
                return DEFAULT_CONFIG
        try:
            with open(CONFIG_FILE, 'r') as f:
                data = json.load(f)
                for key, val in DEFAULT_CONFIG.items():
                    if key not in data: data[key] = val
                return data
        except Exception as e:
            print(f"Error loading config: {e}")
            return DEFAULT_CONFIG

    def save_config(self):
        try:
            self.config["hide_ended_games"] = self.hide_ended_var.get()
            self.config["hide_console"] = self.hide_console_var.get()
            with open(CONFIG_FILE, 'w') as f:
                json.dump(self.config, f, indent=4)
        except Exception as e:
            print(f"Error saving config: {e}")

    def on_hide_ended_toggle(self):
        self.save_config()
        self.update_matches_view()

    def set_status(self, text):
        self.status_label.config(text=text)
        self.root.update_idletasks()

    def fetch_from_api(self):
        print("\n--- Starting API Fetch Sequence ---")
        endpoints = ["/kodi/data.json", "/sports", "/"]
        for i, url in enumerate(API_SERVERS):
            print(f"Checking Server {i+1}: {url}")
            sys.stdout.flush()
            for endpoint in endpoints:
                try:
                    response = requests.get(f"{url}{endpoint}", headers=HEADERS, timeout=5)
                    if response.status_code == 200:
                        try:
                            data = response.json()
                            if 'sports' in data: return data
                        except: pass
                except Exception: pass
        return None

    def refresh_data(self):
        self.set_status("Fetching data...")
        self.refresh_btn.config(state=tk.DISABLED)
        threading.Thread(target=self._refresh_thread, daemon=True).start()

    def _refresh_thread(self):
        data = self.fetch_from_api()
        self.root.after(0, lambda: self._process_data(data))

    def _process_data(self, data):
        self.refresh_btn.config(state=tk.NORMAL)
        if not data:
            self.set_status("Error: API Connection Failed")
            messagebox.showerror("Error", "Could not connect to any API server.")
            return

        self.all_data = data.get('sports', [])
        
        # --- Generate "Currently Online" Category ---
        live_playable_matches = []
        now_ts = datetime.datetime.now().timestamp()
        
        for sport in self.all_data:
            sport_name = sport.get('name', 'Unknown')
            for match in sport.get('matches', []):
                # 1. Must have playable streams
                streams = match.get('streams', [])
                has_playable = any(s.get('media_url') or s.get('direct_url') for s in streams)
                if not has_playable: continue
                
                # 2. Must be Live (timestamp 0 or started within last 4 hours)
                try:
                    start_ts = float(match.get('start_time', 0) or 0)
                    if start_ts > 100000000000: start_ts = start_ts / 1000
                except: start_ts = 0
                
                is_live = False
                if start_ts == 0:
                    is_live = True
                else:
                    diff = now_ts - start_ts
                    if 0 <= diff <= (4 * 3600):
                        is_live = True
                
                if is_live:
                    # Create copy with league name for the aggregated view
                    m_copy = match.copy()
                    m_copy['_league_name'] = sport_name
                    live_playable_matches.append(m_copy)
        
        # Insert virtual category at top
        special_category = {
            'name': "Currently Online", 
            'matches': live_playable_matches
        }
        self.all_data.insert(0, special_category)

        self.set_status(f"Loaded {len(self.all_data)} categories.")
        
        self.sports_listbox.delete(0, tk.END)
        restore_index = 0 # Default to "Currently Online"
        for index, sport in enumerate(self.all_data):
            name = sport.get('name', 'Unknown')
            self.sports_listbox.insert(tk.END, name)
            
            if index == 0:
                self.sports_listbox.itemconfig(index, {'fg': 'green'})
            
            if self.current_category_name and name == self.current_category_name:
                restore_index = index

        if restore_index is not None:
            self.sports_listbox.selection_set(restore_index)
            self.sports_listbox.activate(restore_index)
            self.current_sport_matches = self.all_data[restore_index].get('matches', [])
            self.current_category_name = self.all_data[restore_index].get('name', 'Unknown')
            self.update_matches_view()

    def image_worker(self):
        while True:
            try:
                item_id, url = self.img_load_queue.get()
                try:
                    response = requests.get(url, timeout=5)
                    if response.status_code == 200:
                        data = response.content
                        self.root.after(0, lambda d=data, i=item_id, u=url: self.process_image_data(d, i, u))
                except Exception: pass
                self.img_load_queue.task_done()
            except Exception: pass

    def process_image_data(self, data, item_id, url):
        try:
            image = Image.open(io.BytesIO(data))
            h = 36
            aspect = image.size[0] / image.size[1]
            w = int(h * aspect)
            image = image.resize((w, h), Image.Resampling.LANCZOS)
            photo = ImageTk.PhotoImage(image)
            self.poster_cache[url] = photo
            if self.matches_tree.exists(item_id):
                self.matches_tree.item(item_id, image=photo)
        except Exception: pass

    def on_sport_selected(self, event):
        selection = self.sports_listbox.curselection()
        if not selection: return
        index = selection[0]
        self.current_sport_matches = self.all_data[index].get('matches', [])
        self.current_category_name = self.all_data[index].get('name', 'Unknown')
        self.update_matches_view()

    def on_sport_right_click(self, event):
        try:
            index = self.sports_listbox.nearest(event.y)
            bbox = self.sports_listbox.bbox(index)
            if not bbox or event.y > bbox[1] + bbox[3]: return 

            self.sports_listbox.selection_clear(0, tk.END)
            self.sports_listbox.selection_set(index)
            self.sports_listbox.activate(index)
            self.on_sport_selected(None)
            
            menu = tk.Menu(self.root, tearoff=0)
            menu.add_command(label="View Raw Data", command=self.show_sport_raw_data)
            menu.post(event.x_root, event.y_root)
        except Exception: pass

    def show_raw_data(self):
        if self.raw_data_window and self.raw_data_window.winfo_exists(): self.raw_data_window.destroy()
        selected = self.matches_tree.selection()
        if not selected: return
        match_id = selected[0]
        match_obj = next((m for m in self.current_sport_matches if str(m.get('id')) == str(match_id)), None)
        if not match_obj: return
        
        self.raw_data_window = tk.Toplevel(self.root)
        self.raw_data_window.title(f"Raw Data: {match_obj.get('title')}")
        self.raw_data_window.geometry("700x600")
        text_area = tk.Text(self.raw_data_window, font=("Consolas", 10))
        text_area.pack(fill=tk.BOTH, expand=True)
        try: text_area.insert(tk.END, json.dumps(match_obj, indent=4))
        except: pass
        text_area.config(state=tk.DISABLED)

    def show_sport_raw_data(self):
        if self.raw_data_window and self.raw_data_window.winfo_exists(): self.raw_data_window.destroy()
        selection = self.sports_listbox.curselection()
        if not selection: return
        index = selection[0]
        self.raw_data_window = tk.Toplevel(self.root)
        self.raw_data_window.title("Raw Sport Data")
        self.raw_data_window.geometry("700x600")
        text_area = tk.Text(self.raw_data_window, font=("Consolas", 10))
        text_area.pack(fill=tk.BOTH, expand=True)
        try: text_area.insert(tk.END, json.dumps(self.all_data[index], indent=4))
        except: pass
        text_area.config(state=tk.DISABLED)

    def update_matches_view(self):
        for item in self.matches_tree.get_children():
            self.matches_tree.delete(item)
        if not self.current_sport_matches: return
        
        now_ts = datetime.datetime.now().timestamp()
        
        def get_start_ts(m):
            t = float(m.get('start_time', 0) or 0)
            if t > 100000000000: t = t / 1000
            return t

        sorted_matches = sorted(self.current_sport_matches, key=get_start_ts)
        
        if self.current_category_name == "Currently Online":
            sorted_matches.reverse()

        hide_ended = self.hide_ended_var.get()

        for match in sorted_matches:
            title = match.get('title', 'Unknown Match')
            start_ts = get_start_ts(match)
            match_id = match.get('id')
            streams = match.get('streams', [])
            has_playable_streams = any(s.get('media_url') or s.get('direct_url') for s in streams)
            
            tags = ()
            time_str = ""
            if start_ts == 0:
                time_str = "LIVE 24/7"
                tags = ('playable',) if has_playable_streams else ('live',)
            else:
                dt = datetime.datetime.fromtimestamp(start_ts)
                time_str = dt.strftime("%H:%M")
                diff = now_ts - start_ts
                if hide_ended and diff > (4 * 3600): continue
                
                if has_playable_streams:
                    tags = ('playable',)
                    if 0 <= diff <= (4 * 3600): time_str = f"LIVE {time_str}"
                elif 0 <= diff <= (4 * 3600):
                    time_str = f"LIVE {time_str}"
                    tags = ('live',)
                elif start_ts > now_ts: tags = ('future',)
                else: tags = ('ended',)

            league = match.get('_league_name', self.current_category_name)
            self.matches_tree.insert("", tk.END, iid=match_id, text="", values=(time_str, title, league), tags=tags)
            
            poster_url = match.get('poster')
            if HAS_PILLOW and has_playable_streams and poster_url and poster_url.startswith('http'):
                if poster_url in self.poster_cache:
                    self.matches_tree.item(match_id, image=self.poster_cache[poster_url])
                else:
                    self.img_load_queue.put((match_id, poster_url))

        self.matches_tree.tag_configure('playable', foreground='green', font=('Arial', 10, 'bold'))
        self.matches_tree.tag_configure('live', foreground='red', font=('Arial', 10, 'bold'))
        self.matches_tree.tag_configure('future', foreground='black')
        self.matches_tree.tag_configure('ended', foreground='gray')

    def on_match_double_click(self, event):
        selected = self.matches_tree.selection()
        if not selected: return
        match_id = selected[0]
        match_obj = next((m for m in self.current_sport_matches if str(m.get('id')) == str(match_id)), None)
        if match_obj: self.show_streams_dialog(match_obj)

    def on_right_click(self, event):
        item_id = self.matches_tree.identify_row(event.y)
        if not item_id: return
        self.matches_tree.selection_set(item_id)
        menu = tk.Menu(self.root, tearoff=0)
        menu.add_command(label="Play Match", command=lambda: self.on_match_double_click(None))
        menu.add_separator()
        menu.add_command(label="View Raw Data", command=self.show_raw_data)
        menu.post(event.x_root, event.y_root)

    def show_streams_dialog(self, match):
        streams = match.get('streams', [])
        if not streams:
            messagebox.showinfo("No Streams", "No streams found.")
            return
        if self.stream_window and self.stream_window.winfo_exists(): self.stream_window.destroy()

        self.stream_window = tk.Toplevel(self.root)
        self.stream_window.title(f"Streams: {match.get('title')}")
        self.stream_window.geometry("900x500")
        
        main = ttk.Frame(self.stream_window)
        main.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        
        poster_label = ttk.Label(main)
        has_playable = any(s.get('media_url') or s.get('direct_url') for s in streams)
        poster_url = match.get('poster')
        if HAS_PILLOW and has_playable and poster_url and poster_url.startswith('http'):
            threading.Thread(target=self.load_poster, args=(poster_url, poster_label), daemon=True).start()

        right = ttk.Frame(main)
        right.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=10)
        
        lbl = ttk.Label(right, text="Select a stream:", font=("Arial", 12, "bold"))
        lbl.pack(pady=(0,10))
        
        stream_list = tk.Listbox(right, font=("Arial", 11), height=10)
        stream_list.pack(fill=tk.BOTH, expand=True, pady=5)
        
        for i, s in enumerate(streams):
            lbl_txt = f"Stream {i+1} | {s.get('quality','SD')} | {s.get('language','En')}"
            stream_list.insert(tk.END, lbl_txt)
            if s.get('media_url') or s.get('direct_url'): stream_list.itemconfig(i, {'fg': 'green'})
            elif s.get('url'): stream_list.itemconfig(i, {'fg': 'red'})
            else: stream_list.itemconfig(i, {'fg': 'gray'})

        def play_selected(event=None):
            sel = stream_list.curselection()
            if not sel: return
            s = streams[sel[0]]
            url = s.get('media_url') or s.get('direct_url')
            if url: self.launch_streamlink(url)
            elif s.get('url'):
                if messagebox.askyesno("Web Only", "Open in browser?"): webbrowser.open(s.get('url'))
            else: messagebox.showerror("Error", "No URL.")

        def copy_link():
            sel = stream_list.curselection()
            if not sel: return
            s = streams[sel[0]]
            url = s.get('media_url') or s.get('direct_url') or s.get('url')
            if url:
                self.root.clipboard_clear()
                self.root.clipboard_append(url)
                self.root.update()
                messagebox.showinfo("Copied", url)

        def copy_cmd():
            sel = stream_list.curselection()
            if not sel: return
            s = streams[sel[0]]
            url = s.get('media_url') or s.get('direct_url')
            if not url: return
            cmd = f'streamlink --ipv4 --http-no-ssl-verify "{url}" best --player {PLAYER_CMD}'
            self.root.clipboard_clear()
            self.root.clipboard_append(cmd)
            self.root.update()
            messagebox.showinfo("Copied", "Command copied.")

        def right_click(event):
            try:
                idx = stream_list.nearest(event.y)
                if idx < 0: return
                stream_list.selection_clear(0, tk.END)
                stream_list.selection_set(idx)
                menu = tk.Menu(self.stream_window, tearoff=0)
                menu.add_command(label="Play/Open", command=play_selected)
                menu.add_command(label="Copy Link", command=copy_link)
                menu.add_command(label="Copy Command", command=copy_cmd)
                menu.post(event.x_root, event.y_root)
            except: pass

        stream_list.bind("<Double-1>", play_selected)
        stream_list.bind("<Button-3>", right_click)
        
        btn_frame = ttk.Frame(right)
        btn_frame.pack(fill=tk.X, pady=10)
        ttk.Button(btn_frame, text="Play/Open", command=play_selected).pack(side=tk.RIGHT, padx=10)
        ttk.Button(btn_frame, text="Close", command=self.stream_window.destroy).pack(side=tk.RIGHT)

    def load_poster(self, url, lbl):
        try:
            resp = requests.get(url, timeout=5)
            if resp.status_code == 200:
                img = Image.open(io.BytesIO(resp.content))
                h = 400
                asp = img.size[0]/img.size[1]
                img = img.resize((int(h*asp), h), Image.Resampling.LANCZOS)
                photo = ImageTk.PhotoImage(img)
                def up():
                    lbl.config(image=photo)
                    lbl.image = photo
                    lbl.pack(side=tk.LEFT, padx=(0,20), fill=tk.Y)
                self.root.after(0, up)
        except: pass

    def launch_streamlink(self, url):
        self.set_status(f"Launching: {url}")
        def run():
            cmd = ["streamlink", "--ipv4", "--http-no-ssl-verify", url, "best", "--player", PLAYER_CMD]
            for k,v in HEADERS.items(): cmd.extend(["--http-header", f"{k}={v}"])
            try:
                si = None
                if IS_WINDOWS and self.config.get("hide_console", True):
                    si = subprocess.STARTUPINFO()
                    si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                proc = subprocess.Popen(cmd, startupinfo=si, shell=False, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                try:
                    out, err = proc.communicate(timeout=10)
                    if proc.returncode != 0:
                        err_msg = (err or "") + (out or "")
                        self.root.after(0, lambda: messagebox.showerror("Streamlink Error", f"Failed:\n{err_msg[-300:]}"))
                except subprocess.TimeoutExpired: pass
            except Exception as e:
                self.root.after(0, lambda: messagebox.showerror("Error", str(e)))
        threading.Thread(target=run, daemon=True).start()

if __name__ == "__main__":
    root = tk.Tk()
    try:
        style = ttk.Style()
        style.theme_use('clam') 
    except: pass
    app = StreamedEZApp(root)
    root.mainloop()
