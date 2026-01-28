"""
Clip Trimmer - Fast Batch Video Trimming Tool with VLC Player
Trim multiple MP4 clips quickly with visual timeline and AUDIO preview
NOW WITH SMART FAST MODE: Auto-snaps to keyframes for perfect YouTube/TikTok uploads!
NEW: Multi-cut support - remove multiple sections from the middle of videos!
"""

import os
import sys
import subprocess
import json
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog
import threading
import time
import platform
from send2trash import send2trash

try:
    import vlc
except ImportError:
    print("VLC module not found. Please install: pip install python-vlc")
    vlc = None

# Default folders - CUSTOMIZE THESE!
DEFAULT_SOURCE_FOLDER = r"C:\Archivos\1 RAW SSD"
DEFAULT_OUTPUT_FOLDER = r"D:\Archivos\Android Share"

class ClipTrimmer:
    def __init__(self, root):
        self.root = root
        self.root.title("Clip Trimmer - Visual Video Editor with Multi-Cut")
        self.root.geometry("1400x950")
        
        # State variables
        self.clips = []
        self.current_index = 0
        self.source_folder = DEFAULT_SOURCE_FOLDER if os.path.exists(DEFAULT_SOURCE_FOLDER) else ""
        self.output_folder = DEFAULT_OUTPUT_FOLDER if os.path.exists(DEFAULT_OUTPUT_FOLDER) else ""
        self.in_point = 0.0
        self.out_point = 0.0
        self.duration = 0.0
        self.is_playing = False
        self.ffmpeg_path = "ffmpeg"
        self.ffprobe_path = "ffprobe"
        
        # NEW: Cut regions (middle sections to remove)
        self.cut_regions = []  # List of {'start': float, 'end': float, 'id': int}
        self.next_cut_id = 1
        self.dragging_cut = None  # {'id': int, 'edge': 'start'|'end'}
        self.selected_cut = None
        
        # VLC player
        self.vlc_instance = None
        self.vlc_player = None
        self.current_video_path = None
        self.video_loaded = False
        
        # Timeline
        self.timeline_width = 800
        self.timeline_height = 80
        self.in_marker_x = 0
        self.out_marker_x = self.timeline_width
        self.dragging_marker = None
        self.playback_cursor = None
        
        # Position update
        self.position_update_job = None
        self.monitor_job = None

        # Marker overlay widgets
        self.in_marker_widget = None
        self.out_marker_widget = None
        
        # Setup VLC
        self.setup_vlc()
        
        # Setup UI
        self.setup_ui()
        
        # Bind keyboard shortcuts
        self.setup_shortcuts()
        
    def setup_vlc(self):
        """Initialize VLC instance"""
        if vlc is None:
            return
            
        try:
            args = [
                '--no-xlib',
                '--quiet',
            ]
            self.vlc_instance = vlc.Instance(args)
            self.vlc_player = self.vlc_instance.media_player_new()
        except Exception as e:
            print(f"Error initializing VLC: {e}")
            self.vlc_instance = None
            self.vlc_player = None
        
    def setup_ui(self):
        """Create the user interface"""
        
        # Top frame - Folder selection
        top_frame = ttk.Frame(self.root, padding="10")
        top_frame.pack(fill=tk.X)
        
        ttk.Label(top_frame, text="Source Folder:").grid(row=0, column=0, sticky=tk.W, padx=5)
        self.source_entry = ttk.Entry(top_frame, width=50)
        self.source_entry.grid(row=0, column=1, padx=5)
        self.source_entry.insert(0, self.source_folder)
        ttk.Button(top_frame, text="Browse", command=self.browse_source).grid(row=0, column=2, padx=5)
        
        ttk.Label(top_frame, text="Output Folder:").grid(row=1, column=0, sticky=tk.W, padx=5, pady=5)
        self.output_entry = ttk.Entry(top_frame, width=50)
        self.output_entry.grid(row=1, column=1, padx=5, pady=5)
        self.output_entry.insert(0, self.output_folder)
        ttk.Button(top_frame, text="Browse", command=self.browse_output).grid(row=1, column=2, padx=5, pady=5)
        
        ttk.Button(top_frame, text="Load Clips", command=self.load_clips, 
                   style="Accent.TButton").grid(row=0, column=3, padx=10, rowspan=2)

        # Fast Mode checkbox
        self.fast_mode_var = tk.BooleanVar(value=True)
        self.fast_mode_check = ttk.Checkbutton(
            top_frame, 
            text="⚡ Smart Fast Mode (auto-snaps to keyframes)", 
            variable=self.fast_mode_var
        )
        self.fast_mode_check.grid(row=0, column=4, padx=10, sticky=tk.W)

        # Fast mode info label
        fast_info = ttk.Label(
            top_frame, 
            text="⚡ Smart Fast: 10-100x faster, auto-snaps to keyframes (±0.5s)\n🎯 Quality: Slowest but frame-perfect accuracy",
            font=("Arial", 8),
            foreground="gray"
        )
        fast_info.grid(row=1, column=4, padx=10, sticky=tk.W)
        
        # Middle frame - Video info and controls
        middle_frame = ttk.Frame(self.root, padding="10")
        middle_frame.pack(fill=tk.BOTH, expand=True)
        
        # Left side - Clip list
        list_frame = ttk.LabelFrame(middle_frame, text="Clips Queue", padding="5")
        list_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=False, padx=(0, 10))
        
        self.clip_listbox = tk.Listbox(list_frame, font=("Consolas", 10), width=30)
        self.clip_listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.clip_listbox.bind('<<ListboxSelect>>', self.on_clip_select)
        
        scrollbar = ttk.Scrollbar(list_frame, orient=tk.VERTICAL, command=self.clip_listbox.yview)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.clip_listbox.config(yscrollcommand=scrollbar.set)
        
        # Right side - Video preview and controls
        right_frame = ttk.Frame(middle_frame)
        right_frame.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True)
        
        # Current clip info
        info_frame = ttk.LabelFrame(right_frame, text="Current Clip", padding="10")
        info_frame.pack(fill=tk.X, pady=(0, 10))
        
        self.filename_label = ttk.Label(info_frame, text="No clip loaded", font=("Arial", 12, "bold"))
        self.filename_label.pack(anchor=tk.W)
        
        info_row = ttk.Frame(info_frame)
        info_row.pack(anchor=tk.W)
        
        self.duration_label = ttk.Label(info_row, text="Duration: --:--")
        self.duration_label.pack(side=tk.LEFT, padx=(0, 20))
        
        # NEW: Cut counter
        self.cut_counter_label = ttk.Label(info_row, text="Cuts: 0", font=("Arial", 9, "bold"), foreground="red")
        self.cut_counter_label.pack(side=tk.LEFT, padx=(0, 20))
        
        if vlc is None:
            ttk.Label(info_row, text="⚠️ VLC not installed - install python-vlc for audio preview", 
                     foreground="red", font=("Arial", 9, "bold")).pack(side=tk.LEFT)
        else:
            ttk.Label(info_row, text="✓ Full audio/video preview enabled", 
                     foreground="green", font=("Arial", 9)).pack(side=tk.LEFT)
        
        # Video preview frame
        preview_frame = ttk.LabelFrame(right_frame, text="Video Preview (with Audio)", padding="10")
        preview_frame.pack(fill=tk.BOTH, expand=True, pady=(0, 10))
        
        # VLC player frame
        self.video_frame = ttk.Frame(preview_frame, relief=tk.SUNKEN)
        self.video_frame.pack(fill=tk.BOTH, expand=True)
        
        self.vlc_panel = tk.Frame(self.video_frame, bg='black')
        self.vlc_panel.pack(fill=tk.BOTH, expand=True)
        
        # Preview controls
        preview_controls = ttk.Frame(preview_frame)
        preview_controls.pack(fill=tk.X, pady=(5, 0))
        
        self.play_button = ttk.Button(preview_controls, text="▶ Play Trimmed (SPACE)", 
                                      command=self.play_trimmed_preview, width=25)
        self.play_button.pack(side=tk.LEFT, padx=5)
        
        self.stop_button = ttk.Button(preview_controls, text="⏹ Stop", 
                                     command=self.stop_preview, width=15)
        self.stop_button.pack(side=tk.LEFT, padx=5)
        
        self.current_time_label = ttk.Label(preview_controls, text="00:00.000", font=("Consolas", 10))
        self.current_time_label.pack(side=tk.LEFT, padx=20)
        
        # Volume control
        ttk.Label(preview_controls, text="Vol:").pack(side=tk.LEFT, padx=(20, 5))
        self.volume_scale = ttk.Scale(preview_controls, from_=0, to=100, orient=tk.HORIZONTAL, 
                                      command=self.set_volume, length=100)
        self.volume_scale.set(100)
        self.volume_scale.pack(side=tk.LEFT, padx=5)
        
        # Visual timeline
        timeline_frame = ttk.LabelFrame(right_frame, text="Timeline - Drag Markers | RED BOXES = Cuts to Remove | Right-Click to Delete Cut", padding="10")
        timeline_frame.pack(fill=tk.X, pady=(0, 10))
        
        # NEW: Add Cut button
        timeline_controls = ttk.Frame(timeline_frame)
        timeline_controls.pack(fill=tk.X, pady=(0, 5))
        
        ttk.Button(timeline_controls, text="➕ Add Cut Region", command=self.add_cut_region).pack(side=tk.LEFT, padx=5)
        ttk.Button(timeline_controls, text="🗑️ Clear All Cuts", command=self.clear_all_cuts).pack(side=tk.LEFT, padx=5)
        ttk.Label(timeline_controls, text="(Right-click a cut box to delete it)", 
                 font=("Arial", 8), foreground="gray").pack(side=tk.LEFT, padx=10)
        
        self.timeline_canvas = tk.Canvas(timeline_frame, width=self.timeline_width, 
                        height=self.timeline_height, bg='#2b2b2b')
        self.timeline_canvas.pack(fill=tk.X, expand=True)

        parent_bg = self.root.cget('bg')

        self.in_marker_widget = tk.Canvas(timeline_frame, width=24, height=15, 
                                        bg=parent_bg, highlightthickness=0, cursor="hand2")
        self.in_marker_widget.create_polygon(0, 0, 24, 0, 12, 15, fill="#0066ff", outline="white", width=2)
        self.in_marker_widget.place(x=0, y=0)

        self.out_marker_widget = tk.Canvas(timeline_frame, width=24, height=15,
                                            bg=parent_bg, highlightthickness=0, cursor="hand2")
        self.out_marker_widget.create_polygon(0, 0, 24, 0, 12, 15, fill="#ff0000", outline="white", width=2)
        self.out_marker_widget.place(x=self.timeline_width, y=0)

        self.in_marker_widget.bind('<Button-1>', lambda e: self.start_overlay_drag('in', e))
        self.in_marker_widget.bind('<B1-Motion>', lambda e: self.overlay_drag('in', e))
        self.in_marker_widget.bind('<ButtonRelease-1>', lambda e: self.overlay_release(e))

        self.out_marker_widget.bind('<Button-1>', lambda e: self.start_overlay_drag('out', e))
        self.out_marker_widget.bind('<B1-Motion>', lambda e: self.overlay_drag('out', e))
        self.out_marker_widget.bind('<ButtonRelease-1>', lambda e: self.overlay_release(e))
        
        self.timeline_canvas.bind('<Button-1>', self.timeline_click)
        self.timeline_canvas.bind('<B1-Motion>', self.timeline_drag)
        self.timeline_canvas.bind('<ButtonRelease-1>', self.timeline_release)
        self.timeline_canvas.bind('<Button-3>', self.timeline_right_click)  # NEW: Right-click
        self.timeline_canvas.bind('<Configure>', lambda e: self.draw_timeline())
        
        # Time labels
        time_frame = ttk.Frame(timeline_frame)
        time_frame.pack(fill=tk.X, pady=(5, 0))
        
        ttk.Label(time_frame, text="IN:").grid(row=0, column=0, padx=5)
        self.in_time_label = ttk.Label(time_frame, text="00:00.000", font=("Consolas", 10, "bold"), foreground="blue")
        self.in_time_label.grid(row=0, column=1, padx=5)
        
        ttk.Label(time_frame, text="OUT:").grid(row=0, column=2, padx=(20, 5))
        self.out_time_label = ttk.Label(time_frame, text="00:00.000", font=("Consolas", 10, "bold"), foreground="red")
        self.out_time_label.grid(row=0, column=3, padx=5)
        
        ttk.Label(time_frame, text="Final Duration:").grid(row=0, column=4, padx=(20, 5))
        self.trim_duration_label = ttk.Label(time_frame, text="00:00.000", font=("Consolas", 10, "bold"), foreground="green")
        self.trim_duration_label.grid(row=0, column=5, padx=5)
        
        # Bottom frame - Action buttons
        bottom_frame = ttk.Frame(self.root, padding="10")
        bottom_frame.pack(fill=tk.X, side=tk.BOTTOM)

        button_container = ttk.Frame(bottom_frame)
        button_container.pack(fill=tk.X)

        delete_frame = ttk.Frame(button_container)
        delete_frame.pack(side=tk.LEFT, padx=(0, 20))

        ttk.Button(delete_frame, text="🗑️ Delete Clip (D)", 
                command=self.delete_current_clip, width=20,
                style="Danger.TButton").pack()

        button_frame = ttk.Frame(button_container)
        button_frame.pack(expand=True)

        self.save_button = ttk.Button(button_frame, text="💾 Save to Output (S)", 
                                    command=self.save_and_next, width=25)
        self.save_button.pack(side=tk.LEFT, padx=5)

        ttk.Button(button_frame, text="⏭ Next Clip (N)", 
                command=self.next_clip, width=20).pack(side=tk.LEFT, padx=5)

        ttk.Button(button_frame, text="🔄 Reset Trim (R)", 
                command=self.reset_trim, width=20).pack(side=tk.LEFT, padx=5)

        ttk.Button(button_frame, text="❓ Shortcuts (?)", 
                command=self.show_shortcuts, width=20).pack(side=tk.LEFT, padx=5)
        
        # Status bar
        self.status_label = ttk.Label(bottom_frame, text="Ready. Load clips to start.", 
                                     relief=tk.SUNKEN, padding=5)
        self.status_label.pack(fill=tk.X, pady=(10, 0))
        
    def setup_shortcuts(self):
        """Setup keyboard shortcuts"""
        self.root.bind('<space>', lambda e: self.toggle_playback())
        self.root.bind('s', lambda e: self.save_and_next())
        self.root.bind('n', lambda e: self.next_clip())
        self.root.bind('r', lambda e: self.reset_trim())
        self.root.bind('?', lambda e: self.show_shortcuts())
        self.root.bind('d', lambda e: self.delete_current_clip())
        self.root.bind('c', lambda e: self.add_cut_region())
        
        self.root.bind('<Left>', lambda e: self.nudge_in(-0.1))
        self.root.bind('<Right>', lambda e: self.nudge_in(0.1))
        self.root.bind('<Shift-Left>', lambda e: self.nudge_out(-0.1))
        self.root.bind('<Shift-Right>', lambda e: self.nudge_out(0.1))
        
    # NEW: Cut region management
    def add_cut_region(self):
        """Add a new cut region in the middle of the timeline"""
        if self.duration <= 0:
            messagebox.showwarning("No Video", "Please load a video first")
            return
        
        # Create a 2-second cut region in the middle of the visible area
        middle = (self.in_point + self.out_point) / 2
        cut_start = max(self.in_point, middle - 1.0)
        cut_end = min(self.out_point, middle + 1.0)
        
        # Ensure minimum duration
        if cut_end - cut_start < 0.5:
            cut_end = cut_start + 0.5
        
        new_cut = {
            'id': self.next_cut_id,
            'start': cut_start,
            'end': cut_end
        }
        self.next_cut_id += 1
        self.cut_regions.append(new_cut)
        self.cut_regions.sort(key=lambda x: x['start'])
        
        self.update_cut_counter()
        self.update_time_labels()
        self.draw_timeline()
        self.status_label.config(text=f"Added cut region: {self.format_time(cut_start)} - {self.format_time(cut_end)}")
    
    def clear_all_cuts(self):
        """Remove all cut regions"""
        if not self.cut_regions:
            return
        
        if messagebox.askyesno("Clear Cuts", f"Remove all {len(self.cut_regions)} cut regions?"):
            self.cut_regions = []
            self.update_cut_counter()
            self.update_time_labels()
            self.draw_timeline()
            self.status_label.config(text="All cut regions cleared")
    
    def delete_cut_region(self, cut_id):
        """Delete a specific cut region"""
        self.cut_regions = [c for c in self.cut_regions if c['id'] != cut_id]
        self.update_cut_counter()
        self.update_time_labels()
        self.draw_timeline()
        self.status_label.config(text="Cut region deleted")
    
    def update_cut_counter(self):
        """Update the cut counter label"""
        count = len(self.cut_regions)
        self.cut_counter_label.config(text=f"Cuts: {count}")
    
    def get_cut_at_position(self, x):
        """Find if a cut region exists at the given x position"""
        if self.duration <= 0:
            return None
        
        width = self.timeline_canvas.winfo_width() or self.timeline_width
        time_pos = (x / width) * self.duration
        
        tolerance = 0.2  # 0.2 seconds tolerance
        
        for cut in self.cut_regions:
            if cut['start'] - tolerance <= time_pos <= cut['end'] + tolerance:
                return cut
        return None
    
    def get_cut_edge_at_position(self, x):
        """Check if clicking near a cut edge, return (cut, 'start'|'end') or None"""
        if self.duration <= 0:
            return None
        
        width = self.timeline_canvas.winfo_width() or self.timeline_width
        time_pos = (x / width) * self.duration
        
        tolerance = 0.3  # seconds
        
        for cut in self.cut_regions:
            if abs(cut['start'] - time_pos) < tolerance:
                return (cut, 'start')
            if abs(cut['end'] - time_pos) < tolerance:
                return (cut, 'end')
        return None
    
    def timeline_right_click(self, event):
        """Handle right-click on timeline to delete cut regions"""
        cut = self.get_cut_at_position(event.x)
        if cut:
            self.delete_cut_region(cut['id'])
    
    def calculate_final_duration(self):
        """Calculate final video duration after cuts"""
        total_duration = self.out_point - self.in_point
        
        for cut in self.cut_regions:
            # Only count cuts that are within the trim range
            cut_start = max(cut['start'], self.in_point)
            cut_end = min(cut['end'], self.out_point)
            if cut_start < cut_end:
                total_duration -= (cut_end - cut_start)
        
        return max(0, total_duration)
        
    def browse_source(self):
        """Browse for source folder"""
        folder = filedialog.askdirectory(initialdir=self.source_entry.get())
        if folder:
            self.source_entry.delete(0, tk.END)
            self.source_entry.insert(0, folder)
            
    def browse_output(self):
        """Browse for output folder"""
        folder = filedialog.askdirectory(initialdir=self.output_entry.get())
        if folder:
            self.output_entry.delete(0, tk.END)
            self.output_entry.insert(0, folder)
            
    def load_clips(self):
        """Load all MP4/MOV/AVI clips from source folder"""
        self.source_folder = os.path.normpath(self.source_entry.get())
        
        if not self.source_folder or not os.path.exists(self.source_folder):
            messagebox.showwarning("Invalid Folder", "Please select a valid source folder")
            return
            
        video_extensions = ('.mp4', '.mov', '.avi', '.mkv', '.m4v')
        self.clips = []
        
        for file in os.listdir(self.source_folder):
            if file.lower().endswith(video_extensions):
                self.clips.append(os.path.join(self.source_folder, file))
                
        if not self.clips:
            messagebox.showinfo("No Clips Found", "No video files found in source folder")
            return
            
        self.clips.sort()
        
        self.clip_listbox.delete(0, tk.END)
        for clip in self.clips:
            self.clip_listbox.insert(tk.END, os.path.basename(clip))
            
        self.current_index = 0
        self.clip_listbox.selection_set(0)
        self.load_current_clip()
        
        self.status_label.config(text=f"Loaded {len(self.clips)} clips")
        
    def load_current_clip(self):
        """Load the current clip for preview"""
        if not self.clips or self.current_index >= len(self.clips):
            return
        
        self.stop_preview()
        
        clip_path = self.clips[self.current_index]

        if not os.path.exists(clip_path):
            try:
                self.clip_listbox.delete(self.current_index)
            except Exception:
                pass
            try:
                self.clips.pop(self.current_index)
            except Exception:
                pass

            if self.current_index >= len(self.clips) and len(self.clips) > 0:
                self.current_index = len(self.clips) - 1

            if self.clips:
                self.status_label.config(text=f"Skipped missing file: {os.path.basename(clip_path)}")
                self.clip_listbox.selection_clear(0, tk.END)
                self.clip_listbox.selection_set(self.current_index)
                self.load_current_clip()
            else:
                self.status_label.config(text="Queue complete!")
            return

        self.current_video_path = clip_path
        
        self.filename_label.config(text=os.path.basename(clip_path))
        
        self.duration = self.get_video_duration(clip_path)
        if self.duration <= 0:
            messagebox.showerror("Error", "Could not read video duration")
            return
            
        self.duration_label.config(text=f"Duration: {self.format_time(self.duration)}")
        
        self.in_point = 0.0
        self.out_point = self.duration
        self.cut_regions = []  # Clear cuts when loading new clip
        self.update_cut_counter()
        self.update_time_labels()
        
        if self.vlc_player and self.vlc_instance:
            try:
                self.vlc_player.stop()
                time.sleep(0.1)
                
                media = self.vlc_instance.media_new(clip_path)
                self.vlc_player.set_media(media)
                
                if sys.platform.startswith('linux'):
                    self.vlc_player.set_xwindow(self.vlc_panel.winfo_id())
                elif sys.platform == 'win32':
                    self.vlc_player.set_hwnd(self.vlc_panel.winfo_id())
                elif sys.platform == 'darwin':
                    self.vlc_player.set_nsobject(self.vlc_panel.winfo_id())
                
                media.parse()
                
                self.video_loaded = True
                self.is_playing = False
                self.play_button.config(text="▶ Play Trimmed (SPACE)")
                self.status_label.config(text=f"Loaded: {os.path.basename(clip_path)}")
                
            except Exception as e:
                messagebox.showerror("VLC Error", f"Error loading video: {e}")
                self.video_loaded = False
        
        self.draw_timeline()
        
    def get_video_duration(self, video_path):
        """Get video duration using ffprobe"""
        try:
            cmd = [
                self.ffprobe_path,
                '-v', 'error',
                '-show_entries', 'format=duration',
                '-of', 'json',
                video_path
            ]
            
            result = subprocess.run(cmd, capture_output=True, text=True, 
                                  creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == 'win32' else 0)
            
            if result.returncode == 0:
                data = json.loads(result.stdout)
                duration = float(data['format']['duration'])
                return duration
            else:
                return 0.0
                
        except Exception as e:
            print(f"Error getting duration: {e}")
            return 0.0
    
    def find_nearest_keyframe(self, video_path, target_time, direction='before'):
        """Find nearest keyframe to target time
        direction: 'before' finds previous keyframe, 'after' finds next keyframe"""
        try:
            # Get all keyframes with their timestamps
            cmd = [
                self.ffprobe_path,
                '-v', 'error',
                '-select_streams', 'v:0',
                '-show_entries', 'packet=pts_time,flags',
                '-of', 'json',
                video_path
            ]
            
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=10,
                                  creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == 'win32' else 0)
            
            if result.returncode != 0:
                return target_time
            
            data = json.loads(result.stdout)
            packets = data.get('packets', [])
            
            # Extract keyframe timestamps
            keyframes = []
            for packet in packets:
                if 'K' in packet.get('flags', ''):  # 'K' flag means keyframe
                    try:
                        pts = float(packet.get('pts_time', 0))
                        keyframes.append(pts)
                    except (ValueError, TypeError):
                        continue
            
            if not keyframes:
                return target_time
            
            keyframes.sort()
            
            # Find nearest keyframe based on direction
            if direction == 'before':
                # Find largest keyframe <= target_time
                valid = [kf for kf in keyframes if kf <= target_time]
                return valid[-1] if valid else keyframes[0]
            else:  # 'after'
                # Find smallest keyframe >= target_time
                valid = [kf for kf in keyframes if kf >= target_time]
                return valid[0] if valid else keyframes[-1]
                
        except Exception as e:
            print(f"Error finding keyframe: {e}")
            return target_time
            
    def format_time(self, seconds):
        """Format seconds as MM:SS.mmm"""
        if seconds < 0:
            seconds = 0
        minutes = int(seconds // 60)
        secs = seconds % 60
        return f"{minutes:02d}:{secs:06.3f}"
        
    def draw_timeline(self):
        """Draw the timeline with markers, cut regions, and playback cursor"""
        canvas = self.timeline_canvas
        canvas.delete('all')

        width = canvas.winfo_width() or self.timeline_width
        height = canvas.winfo_height() or self.timeline_height

        canvas.create_rectangle(0, 0, width, height, fill='#2b2b2b', outline='')

        if self.duration <= 0:
            return

        in_x = (self.in_point / self.duration) * width
        out_x = (self.out_point / self.duration) * width

        self.in_marker_x = in_x
        self.out_marker_x = out_x

        region_top = 0
        region_bottom = height - 1
        
        # Draw the active region (green)
        canvas.create_rectangle(self.in_marker_x, region_top, self.out_marker_x, region_bottom,
                               fill='#2d5016', outline='')

        # NEW: Draw cut regions (red boxes)
        for cut in self.cut_regions:
            cut_start_x = (cut['start'] / self.duration) * width
            cut_end_x = (cut['end'] / self.duration) * width
            
            # Only draw if within bounds
            if cut_end_x >= 0 and cut_start_x <= width:
                canvas.create_rectangle(cut_start_x, region_top, cut_end_x, region_bottom,
                                      fill='#8B0000', outline='#FF0000', width=2, tags=f"cut_{cut['id']}")
                
                # Draw handles on edges
                handle_size = 8
                canvas.create_rectangle(cut_start_x - 2, region_top, cut_start_x + 2, region_bottom,
                                      fill='#FF4444', outline='white', width=1)
                canvas.create_rectangle(cut_end_x - 2, region_top, cut_end_x + 2, region_bottom,
                                      fill='#FF4444', outline='white', width=1)
                
                # Label the cut
                mid_x = (cut_start_x + cut_end_x) / 2
                canvas.create_text(mid_x, height / 2, text="CUT", fill='white', 
                                 font=('Arial', 10, 'bold'))

        # Draw playback cursor
        if self.playback_cursor is not None:
            cursor_x = max(0, min(self.playback_cursor, width))
            canvas.create_line(cursor_x, region_top, cursor_x, region_bottom,
                              fill='#FFFFFF', width=2, tags='cursor')

        # Draw time markers
        num_markers = 10
        for i in range(num_markers + 1):
            x = (i / num_markers) * width
            time_val = (i / num_markers) * self.duration
            canvas.create_line(x, height - 10, x, height, fill='#666666', width=1)
            canvas.create_text(x, height - 15, text=self.format_time(time_val),
                            fill='#999999', font=('Consolas', 7))

        # Draw IN/OUT markers
        tri_h = min(24, max(14, height // 5))
        handle_margin = 12

        in_left = max(0, self.in_marker_x - handle_margin)
        in_right = min(width, self.in_marker_x + handle_margin)
        canvas.create_polygon(in_left, 0,
                            in_right, 0,
                            self.in_marker_x, tri_h,
                            fill='#0066ff', outline='white', width=2, tags='marker')

        out_left = max(0, self.out_marker_x - handle_margin)
        out_right = min(width, self.out_marker_x + handle_margin)
        canvas.create_polygon(out_left, 0,
                            out_right, 0,
                            self.out_marker_x, tri_h,
                            fill='#ff0000', outline='white', width=2, tags='marker')

        if self.in_marker_widget and self.out_marker_widget:
            self.in_marker_widget.place(x=int(self.in_marker_x - 12), y=-2)
            self.out_marker_widget.place(x=int(self.out_marker_x - 12), y=-2)
    
    def get_next_cut_time(self, current_time):
        """Get the next cut region that current_time enters, return end time or None"""
        for cut in sorted(self.cut_regions, key=lambda x: x['start']):
            if cut['start'] <= current_time < cut['end']:
                return cut['end']
        return None
    
    def update_playback_cursor(self):
        """Update the white playback cursor position on timeline"""
        if not self.video_loaded or not self.vlc_player or not self.is_playing:
            return
        
        try:
            current_time = self.vlc_player.get_time() / 1000.0
            
            # NEW: Check if we're in a cut region and should skip
            skip_to = self.get_next_cut_time(current_time)
            if skip_to is not None:
                self.vlc_player.set_time(int(skip_to * 1000))
                current_time = skip_to
            
            if current_time >= 0 and self.duration > 0:
                width = self.timeline_canvas.winfo_width() or self.timeline_width
                self.playback_cursor = (current_time / self.duration) * width

                self.draw_timeline()
                
                self.current_time_label.config(text=self.format_time(current_time))
        except:
            pass
        
        if self.is_playing:
            self.position_update_job = self.root.after(50, self.update_playback_cursor)
    
    def timeline_click(self, event):
        """Handle timeline click"""
        # Check if clicking on a cut region edge first
        cut_edge = self.get_cut_edge_at_position(event.x)
        if cut_edge:
            cut, edge = cut_edge
            self.dragging_cut = {'id': cut['id'], 'edge': edge}
            return
        
        # Check if clicking inside a cut region
        cut = self.get_cut_at_position(event.x)
        if cut:
            self.selected_cut = cut['id']
            return
        
        # Otherwise handle trim markers
        tolerance = 15
        
        if abs(event.x - self.out_marker_x) < tolerance:
            self.dragging_marker = 'out'
        elif abs(event.x - self.in_marker_x) < tolerance:
            self.dragging_marker = 'in'
        else:
            width = self.timeline_canvas.winfo_width() or self.timeline_width
            ratio = max(0, min(1, event.x / width))
            time_pos = ratio * self.duration
            self.jump_to_time(time_pos)
            
    def timeline_drag(self, event):
        """Handle timeline drag"""
        if self.duration <= 0:
            return
        
        width = self.timeline_canvas.winfo_width() or self.timeline_width
        ratio = max(0, min(1, event.x / width))
        new_time = ratio * self.duration
        
        # NEW: Handle cut region dragging
        if self.dragging_cut:
            cut = next((c for c in self.cut_regions if c['id'] == self.dragging_cut['id']), None)
            if cut:
                if self.dragging_cut['edge'] == 'start':
                    cut['start'] = max(self.in_point, min(new_time, cut['end'] - 0.1))
                else:  # 'end'
                    cut['end'] = max(cut['start'] + 0.1, min(new_time, self.out_point))
                
                self.update_time_labels()
                self.draw_timeline()
            return
        
        # Handle trim markers
        if self.dragging_marker == 'in':
            self.in_point = max(0, min(new_time, self.out_point - 0.1))
        elif self.dragging_marker == 'out':
            self.out_point = max(self.in_point + 0.1, min(new_time, self.duration))
            
        self.update_time_labels()
        self.draw_timeline()
        
    def timeline_release(self, event):
        """Handle timeline release"""
        if self.dragging_cut:
            self.dragging_cut = None
            self.status_label.config(text="Cut region adjusted")
        elif self.dragging_marker:
            if self.dragging_marker == 'in':
                self.jump_to_time(self.in_point)
            elif self.dragging_marker == 'out':
                self.jump_to_time(self.out_point)
                
            self.dragging_marker = None
            self.status_label.config(text=f"IN: {self.format_time(self.in_point)} | OUT: {self.format_time(self.out_point)}")

    def start_overlay_drag(self, marker, event):
        """Start dragging an overlay marker"""
        self.dragging_marker = marker
    
    def overlay_drag(self, marker, event):
        """Handle overlay marker drag"""
        if self.dragging_marker is None or self.duration <= 0:
            return
        
        widget = self.in_marker_widget if marker == 'in' else self.out_marker_widget
        canvas_x = self.timeline_canvas.winfo_rootx()
        mouse_x = widget.winfo_rootx() + event.x - canvas_x
        
        width = self.timeline_canvas.winfo_width() or self.timeline_width
        ratio = max(0, min(1, mouse_x / width))
        new_time = ratio * self.duration
        
        if marker == 'in':
            self.in_point = max(0, min(new_time, self.out_point - 0.1))
        elif marker == 'out':
            self.out_point = max(self.in_point + 0.1, min(new_time, self.duration))
        
        self.update_time_labels()
        self.draw_timeline()
        
    def overlay_release(self, event):
        """Handle overlay marker release"""
        if self.dragging_marker:
            if self.dragging_marker == 'in':
                self.jump_to_time(self.in_point)
            elif self.dragging_marker == 'out':
                self.jump_to_time(self.out_point)
            
            self.dragging_marker = None
            self.status_label.config(text=f"IN: {self.format_time(self.in_point)} | OUT: {self.format_time(self.out_point)}")
        
    def update_time_labels(self):
        """Update time labels"""
        self.in_time_label.config(text=self.format_time(self.in_point))
        self.out_time_label.config(text=self.format_time(self.out_point))
        
        # NEW: Calculate final duration accounting for cuts
        final_duration = self.calculate_final_duration()
        self.trim_duration_label.config(text=self.format_time(final_duration))
        
    def jump_to_time(self, time_seconds):
        """Jump to specific time in video"""
        if not self.vlc_player or not self.video_loaded:
            return
            
        try:
            self.vlc_player.set_time(int(time_seconds * 1000))
            self.current_time_label.config(text=self.format_time(time_seconds))
            
            if self.duration > 0:
                width = self.timeline_canvas.winfo_width() or self.timeline_width
                self.playback_cursor = (time_seconds / self.duration) * width
                self.draw_timeline()
        except Exception as e:
            print(f"Error jumping to time: {e}")
            
    def play_trimmed_preview(self):
        """Play the trimmed section, skipping cut regions"""
        if not self.vlc_player or not self.video_loaded:
            messagebox.showwarning("No Video", "Please load a video first")
            return
        
        if self.monitor_job:
            self.root.after_cancel(self.monitor_job)
            self.monitor_job = None
        if self.position_update_job:
            self.root.after_cancel(self.position_update_job)
            self.position_update_job = None

        try:
            self.vlc_player.set_time(int(self.in_point * 1000))
            
            if self.duration > 0:
                width = self.timeline_canvas.winfo_width() or self.timeline_width
                self.playback_cursor = (self.in_point / self.duration) * width
                self.draw_timeline()
            
            self.vlc_player.play()
            self.is_playing = True
            self.play_button.config(text="⏸ Pause (SPACE)")

            time.sleep(0.05)
            
            self.monitor_playback()
            self.update_playback_cursor()
            
        except Exception as e:
            messagebox.showerror("Playback Error", f"Error starting playback: {e}")
            self.is_playing = False
            self.play_button.config(text="▶ Play Trimmed (SPACE)")
            
    def monitor_playback(self):
        """Monitor playback and stop at OUT point"""
        if not self.is_playing or not self.vlc_player:
            return
            
        try:
            current_time = self.vlc_player.get_time() / 1000.0
            
            if current_time >= self.out_point:
                self.stop_preview()
                return
                
            if not self.vlc_player.is_playing():
                self.is_playing = False
                self.play_button.config(text="▶ Play Trimmed (SPACE)")
                self.playback_cursor = None
                self.vlc_player.set_time(int(self.in_point * 1000))
                self.draw_timeline()
                return
                
        except Exception as e:
            pass
            
        if self.is_playing:
            self.monitor_job = self.root.after(50, self.monitor_playback)
            
    def stop_preview(self):
        """Stop video playback and reset to ready state"""
        if self.monitor_job:
            self.root.after_cancel(self.monitor_job)
            self.monitor_job = None
        if self.position_update_job:
            self.root.after_cancel(self.position_update_job)
            self.position_update_job = None
        
        self.is_playing = False
        self.play_button.config(text="▶ Play Trimmed (SPACE)")
        
        if self.vlc_player and self.video_loaded:
            try:
                self.vlc_player.stop()
                time.sleep(0.05)
                
                if self.current_video_path:
                    media = self.vlc_instance.media_new(self.current_video_path)
                    self.vlc_player.set_media(media)
                    
                    if sys.platform.startswith('linux'):
                        self.vlc_player.set_xwindow(self.vlc_panel.winfo_id())
                    elif sys.platform == 'win32':
                        self.vlc_player.set_hwnd(self.vlc_panel.winfo_id())
                    elif sys.platform == 'darwin':
                        self.vlc_player.set_nsobject(self.vlc_panel.winfo_id())
                    
                    self.vlc_player.set_time(int(self.in_point * 1000))
                
                self.playback_cursor = None
                self.draw_timeline()
                
            except Exception as e:
                print(f"Error stopping: {e}")
                
    def toggle_playback(self):
        """Toggle play/pause"""
        if self.is_playing:
            self.stop_preview()
        else:
            self.play_trimmed_preview()
            
    def set_volume(self, value):
        """Set volume"""
        if self.vlc_player:
            try:
                self.vlc_player.audio_set_volume(int(float(value)))
            except:
                pass
                
    def nudge_in(self, delta):
        """Nudge IN point"""
        self.in_point = max(0, min(self.in_point + delta, self.out_point - 0.1))
        self.update_time_labels()
        self.draw_timeline()
        self.jump_to_time(self.in_point)
        
    def nudge_out(self, delta):
        """Nudge OUT point"""
        self.out_point = max(self.in_point + 0.1, min(self.out_point + delta, self.duration))
        self.update_time_labels()
        self.draw_timeline()
        self.jump_to_time(self.out_point)
        
    def reset_trim(self):
        """Reset trim points to full duration and clear cuts"""
        self.in_point = 0.0
        self.out_point = self.duration
        self.cut_regions = []
        self.update_cut_counter()
        self.update_time_labels()
        self.draw_timeline()
        self.jump_to_time(0)
        self.status_label.config(text="Trim points and cuts reset")
        
    def save_and_next(self):
        """Save trimmed clip to OUTPUT folder and move to next"""
        if not self.clips or self.current_index >= len(self.clips):
            return
            
        self.output_folder = self.output_entry.get()
        if not self.output_folder:
            messagebox.showwarning("No Output Folder", "Please select an output folder")
            return
            
        if self.out_point <= self.in_point:
            messagebox.showerror("Invalid Trim", "OUT point must be greater than IN point")
            return
        
        current_filename = Path(self.clips[self.current_index]).stem
        extension = Path(self.clips[self.current_index]).suffix

        new_name = simpledialog.askstring(
            "Save As",
            "Enter filename (without extension):",
            initialvalue=current_filename
        )

        if not new_name:
            return
            
        new_name = new_name.strip()
        if not new_name:
            return
        self.output_filename = new_name + extension
            
        self.stop_preview()
            
        self.save_button.config(state='disabled')
        self.status_label.config(text="Processing...")
        self.root.update()
        
        threading.Thread(target=self._trim_and_save, daemon=True).start()
        
    def _trim_and_save(self):
        """Trim video with cuts and save to OUTPUT folder"""
        clip_path = self.clips[self.current_index]
        
        try:
            output_path = Path(self.output_folder)
            output_path.mkdir(parents=True, exist_ok=True)
            
            output_file = output_path / self.output_filename
            
            if self.vlc_player:
                try:
                    self.vlc_player.stop()
                except:
                    pass
            
            use_fast_mode = self.fast_mode_var.get()
            
            # Build segment list for ffmpeg
            segments = []
            current_time = self.in_point
            
            # Sort cut regions
            sorted_cuts = sorted(self.cut_regions, key=lambda x: x['start'])
            
            # Filter cuts to only those within trim range
            active_cuts = [c for c in sorted_cuts 
                          if c['end'] > self.in_point and c['start'] < self.out_point]
            
            if not active_cuts:
                # No cuts, simple trim
                segments.append((self.in_point, self.out_point))
            else:
                # Build segments between cuts
                for cut in active_cuts:
                    cut_start = max(cut['start'], self.in_point)
                    cut_end = min(cut['end'], self.out_point)
                    
                    if current_time < cut_start:
                        segments.append((current_time, cut_start))
                    
                    current_time = cut_end
                
                # Add final segment after last cut
                if current_time < self.out_point:
                    segments.append((current_time, self.out_point))
            
            if not segments:
                self.root.after(0, lambda: messagebox.showerror("Error", "No valid segments to save"))
                self.root.after(0, lambda: self.save_button.config(state='normal'))
                return
            
            # For single segment, use simple trim
            if len(segments) == 1:
                start, end = segments[0]
                
                if use_fast_mode:
                    self.root.after(0, lambda: self.status_label.config(
                        text="⚡ Finding nearest keyframes..."))
                    
                    actual_in = self.find_nearest_keyframe(clip_path, start, 'before')
                    actual_out = self.find_nearest_keyframe(clip_path, end, 'after')
                    
                    cmd = [
                        self.ffmpeg_path,
                        '-ss', str(actual_in),
                        '-i', clip_path,
                        '-t', str(actual_out - actual_in),
                        '-c', 'copy',
                        '-avoid_negative_ts', '1',
                        '-y',
                        str(output_file)
                    ]
                else:
                    cmd = [
                        self.ffmpeg_path,
                        '-i', clip_path,
                        '-ss', str(start),
                        '-t', str(end - start),
                        '-c:v', 'libx264',
                        '-preset', 'fast',
                        '-crf', '18',
                        '-force_key_frames', 'expr:gte(t,0)',
                        '-g', '30',
                        '-movflags', '+faststart',
                        '-c:a', 'aac',
                        '-b:a', '192k',
                        '-ar', '48000',
                        '-y',
                        str(output_file)
                    ]
            else:
                # Multiple segments - need concat
                self.root.after(0, lambda: self.status_label.config(
                    text=f"✂️ Processing {len(segments)} segments with {len(active_cuts)} cuts..."))
                
                temp_dir = output_path / "temp_segments"
                temp_dir.mkdir(exist_ok=True)
                
                segment_files = []
                
                for i, (start, end) in enumerate(segments):
                    seg_file = temp_dir / f"segment_{i}.mp4"
                    segment_files.append(seg_file)
                    
                    if use_fast_mode:
                        actual_in = self.find_nearest_keyframe(clip_path, start, 'before')
                        actual_out = self.find_nearest_keyframe(clip_path, end, 'after')
                        
                        cmd = [
                            self.ffmpeg_path,
                            '-ss', str(actual_in),
                            '-i', clip_path,
                            '-t', str(actual_out - actual_in),
                            '-c', 'copy',
                            '-avoid_negative_ts', '1',
                            '-y',
                            str(seg_file)
                        ]
                    else:
                        cmd = [
                            self.ffmpeg_path,
                            '-i', clip_path,
                            '-ss', str(start),
                            '-t', str(end - start),
                            '-c:v', 'libx264',
                            '-preset', 'fast',
                            '-crf', '18',
                            '-c:a', 'aac',
                            '-b:a', '192k',
                            '-y',
                            str(seg_file)
                        ]
                    
                    result = subprocess.run(cmd, capture_output=True, text=True,
                                          creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == 'win32' else 0)
                    
                    if result.returncode != 0 or not seg_file.exists():
                        raise Exception(f"Failed to create segment {i}")
                
                # Create concat list
                concat_file = temp_dir / "concat_list.txt"
                with open(concat_file, 'w') as f:
                    for seg in segment_files:
                        f.write(f"file '{seg.absolute()}'\n")
                
                # Concatenate segments
                cmd = [
                    self.ffmpeg_path,
                    '-f', 'concat',
                    '-safe', '0',
                    '-i', str(concat_file),
                    '-c', 'copy',
                    '-y',
                    str(output_file)
                ]
                
                result = subprocess.run(cmd, capture_output=True, text=True,
                                      creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == 'win32' else 0)
                
                # Cleanup temp files
                import shutil
                try:
                    shutil.rmtree(temp_dir)
                except:
                    pass
                
                if result.returncode != 0 or not output_file.exists():
                    raise Exception("Failed to concatenate segments")
            
            if not output_file.exists():
                result = subprocess.run(cmd, capture_output=True, text=True,
                                      creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == 'win32' else 0)
            
            if output_file.exists():
                mode_text = "⚡ SMART FAST" if use_fast_mode else "🎯 QUALITY"
                if len(segments) > 1:
                    mode_text += f" ({len(active_cuts)} cuts removed)"
                self.root.after(0, lambda: self._save_complete(str(output_file), mode_text))
            else:
                error_msg = "Unknown error"
                self.root.after(0, lambda: messagebox.showerror("FFmpeg Error", 
                    f"Error processing video:\n{error_msg}"))
                self.root.after(0, lambda: self.save_button.config(state='normal'))
                
        except Exception as e:
            self.root.after(0, lambda: messagebox.showerror("Error", f"Error processing video: {e}"))
            self.root.after(0, lambda: self.save_button.config(state='normal'))

    def _save_complete(self, output_path, mode_text=""):
        """Called when save is complete"""
        self.save_button.config(state='normal')
        mode_prefix = f"{mode_text} " if mode_text else ""
        self.status_label.config(text=f"{mode_prefix}✅ Saved to: {Path(output_path).name}")
        
        current_item = self.clip_listbox.get(self.current_index)
        if not current_item.startswith("✓"):
            self.clip_listbox.delete(self.current_index)
            self.clip_listbox.insert(self.current_index, f"✓ {current_item}")
            self.clip_listbox.itemconfig(self.current_index, fg='green')

        original_file = self.clips[self.current_index] if self.current_index < len(self.clips) else None
        removed = False
        try:
            if original_file:
                original_file = os.path.normpath(original_file)
                if os.path.exists(original_file):
                    send2trash(original_file)
                    print(f"Moved to trash: {original_file}")
                    removed = True
        except Exception as e:
            print(f"Warning: Could not move to trash: {e}")
        
        if removed:
            try:
                self.clip_listbox.delete(self.current_index)
            except Exception:
                pass
            try:
                self.clips.pop(self.current_index)
            except Exception:
                pass

            if self.current_index >= len(self.clips) and len(self.clips) > 0:
                self.current_index = len(self.clips) - 1

        time.sleep(0.2)
        if self.clips:
            self.clip_listbox.selection_clear(0, tk.END)
            self.clip_listbox.selection_set(self.current_index)
            self.clip_listbox.see(self.current_index)
            self.load_current_clip()
        else:
            self.status_label.config(text="Queue complete!")
        
    def next_clip(self):
        """Move to next clip in queue"""
        if self.current_index < len(self.clips) - 1:
            self.current_index += 1
            self.clip_listbox.selection_clear(0, tk.END)
            self.clip_listbox.selection_set(self.current_index)
            self.clip_listbox.see(self.current_index)
            self.load_current_clip()
        else:
            messagebox.showinfo("Queue Complete", "All clips processed!")
            self.status_label.config(text="Queue complete!")

    def delete_current_clip(self):
        """Delete current clip and move to next"""
        if not self.clips or self.current_index >= len(self.clips):
            return
        
        clip_path = os.path.normpath(self.clips[self.current_index])
        clip_name = os.path.basename(clip_path)
        
        self.stop_preview()
        
        try:
            if os.path.exists(clip_path):
                send2trash(clip_path)
                self.status_label.config(text=f"🗑️ Deleted: {clip_name}")
            
            self.clip_listbox.delete(self.current_index)
            self.clips.pop(self.current_index)
            
            if self.current_index >= len(self.clips) and len(self.clips) > 0:
                self.current_index = len(self.clips) - 1
            
            if self.clips:
                self.clip_listbox.selection_clear(0, tk.END)
                self.clip_listbox.selection_set(self.current_index)
                self.clip_listbox.see(self.current_index)
                self.load_current_clip()
            else:
                self.status_label.config(text="Queue complete!")
                
        except Exception as e:
            messagebox.showerror("Delete Error", f"Could not delete file:\n{e}")
            
    def on_clip_select(self, event):
        """Handle clip selection from listbox"""
        selection = self.clip_listbox.curselection()
        if selection:
            self.stop_preview()
            self.current_index = selection[0]
            self.load_current_clip()
        
    def show_shortcuts(self):
        """Show keyboard shortcuts help"""
        shortcuts = """
KEYBOARD SHORTCUTS:
═══════════════════════════════════════
SPACE       - Play/Pause trimmed preview
S           - Save to Output folder & reload
N           - Skip to next clip
R           - Reset trim points
?           - Show this help
D           - Delete current clip

FINE CONTROL:
←  →        - Nudge IN point (0.1s)
⇧← ⇧→       - Nudge OUT point (0.1s)

MOUSE CONTROLS:
• Drag blue IN marker
• Drag red OUT marker  
• Click timeline to jump

SMART FAST MODE (NEW!):
⚡ Auto-snaps to nearest keyframes
✅ Perfect for YouTube/TikTok/Instagram
✅ 10-100x faster than Quality Mode
✅ No black frames or frozen video
⚠️ May adjust trim points ±0.5s

QUALITY MODE:
🎯 Frame-perfect accuracy
🎯 No keyframe snapping
⏱️ Slower (30-60 seconds per clip)

WORKFLOW:
1. Load clips from source folder
2. Adjust IN/OUT markers
3. Preview with SPACE
4. Save (S) - uses Smart Fast Mode by default
5. Originals moved to trash after save
        """
        messagebox.showinfo("Keyboard Shortcuts", shortcuts)


def main():
    """Main entry point"""
    
    if vlc is None:
        response = messagebox.askyesno("VLC Not Installed",
            "python-vlc is not installed. Audio preview will not work.\n\n"
            "Install with: pip install python-vlc\n\n"
            "You also need VLC Media Player installed on your system.\n\n"
            "Do you want to continue anyway?")
        if not response:
            sys.exit(1)
    
    try:
        subprocess.run(['ffmpeg', '-version'], capture_output=True, check=True,
                      creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == 'win32' else 0)
    except (subprocess.CalledProcessError, FileNotFoundError):
        response = messagebox.askyesno("FFmpeg Not Found",
            "FFmpeg is not installed or not in PATH.\n\n"
            "This tool requires FFmpeg to work.\n\n"
            "Do you want to continue anyway?")
        if not response:
            sys.exit(1)
    
    root = tk.Tk()
    app = ClipTrimmer(root)
    root.mainloop()


if __name__ == "__main__":
    main()