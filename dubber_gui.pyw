"""
Auto Video Dubber - GUI Launcher
Minimal graphical interface for the dubbing pipeline.
"""

import os
import sys
import threading
import subprocess
import tkinter as tk
from tkinter import filedialog, scrolledtext

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))


class DubberApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Auto Video Dubber (EN -> UA)")
        self.root.geometry("700x480")
        self.root.configure(bg="#1e1e2e")
        self.root.resizable(False, False)

        # --- Title ---
        tk.Label(root, text="Auto Video Dubber", font=("Inter", 20, "bold"),
                 fg="#cdd6f4", bg="#1e1e2e").pack(pady=(20, 5))
        tk.Label(root, text="English -> Ukrainian", font=("Inter", 10),
                 fg="#9399b2", bg="#1e1e2e").pack(pady=(0, 5))
        
        # Attribution
        attr_label = tk.Label(root, text="Created by DemianUA | TG: t.me/CryptoTravelsWithDmytro", 
                              font=("Inter", 9, "italic"), fg="#89b4fa", bg="#1e1e2e", cursor="hand2")
        attr_label.pack(pady=(0, 20))
        attr_label.bind("<Button-1>", lambda e: __import__("webbrowser").open_new("https://t.me/CryptoTravelsWithDmytro"))

        # --- Input frame ---
        frame = tk.Frame(root, bg="#1e1e2e")
        frame.pack(fill="x", padx=24)

        tk.Label(frame, text="Video file or Web URL (YouTube, Twitter/X):",
                 font=("Segoe UI", 10), fg="#a6adc8",
                 bg="#1e1e2e", anchor="w").pack(fill="x")

        input_row = tk.Frame(frame, bg="#1e1e2e")
        input_row.pack(fill="x", pady=(4, 0))

        self.path_var = tk.StringVar()
        self.entry = tk.Entry(input_row, textvariable=self.path_var,
                              font=("Segoe UI", 11), bg="#313244",
                              fg="#cdd6f4", insertbackground="#cdd6f4",
                              relief="flat", bd=0)
        self.entry.pack(side="left", fill="x", expand=True, ipady=6, padx=(0, 8))

        # Keyboard shortcuts - robust for all layouts
        def _on_key(e):
            if getattr(e, 'state', 0) & 4:  # Control is pressed
                if getattr(e, 'keycode', 0) == 86:  # Hardware 'V' key
                    self._paste()
                    return "break"
                elif getattr(e, 'keycode', 0) == 65:  # Hardware 'A' key
                    self.entry.select_range(0, "end")
                    return "break"
        self.entry.bind("<Key>", _on_key)

        # Right-click context menu
        self.ctx_menu = tk.Menu(root, tearoff=0, bg="#313244", fg="#cdd6f4")
        self.ctx_menu.add_command(label="Paste", command=self._paste)
        self.ctx_menu.add_command(label="Copy", command=lambda: self.root.clipboard_append(self.entry.selection_get()) if self.entry.selection_present() else None)
        self.ctx_menu.add_command(label="Clear", command=lambda: self.path_var.set(""))
        self.entry.bind("<Button-3>", lambda e: self.ctx_menu.tk_popup(e.x_root, e.y_root))

        self.browse_btn = tk.Button(input_row, text="Browse",
                                    font=("Segoe UI", 10),
                                    bg="#45475a", fg="#cdd6f4",
                                    activebackground="#585b70",
                                    activeforeground="#cdd6f4",
                                    relief="flat", cursor="hand2",
                                    command=self.browse_file)
        self.browse_btn.pack(side="right", ipady=4, ipadx=10)

        # --- Start button ---
        self.start_btn = tk.Button(root, text="Start Dubbing",
                                   font=("Segoe UI", 12, "bold"),
                                   bg="#a6e3a1", fg="#1e1e2e",
                                   activebackground="#94e2d5",
                                   activeforeground="#1e1e2e",
                                   relief="flat", cursor="hand2",
                                   command=self.start_dubbing)
        self.start_btn.pack(pady=14, ipadx=24, ipady=6)

        # --- Log area ---
        self.log_frame = tk.Frame(root, bg="#1e1e2e")
        self.log_frame.pack(fill="both", expand=True, padx=24, pady=(0, 18))
        
        self.bottom_frame = tk.Frame(self.log_frame, bg="#1e1e2e")
        self.bottom_frame.pack(side="bottom", fill="x")
        
        self.open_btn = tk.Button(self.bottom_frame, text="Відкрити готовий файл 📂", 
                                  font=("Inter", 12, "bold"), bg="#a6e3a1", fg="#1e1e2e",
                                  activebackground="#89dceb", activeforeground="#1e1e2e",
                                  relief="flat", cursor="hand2", command=self.open_file)
        
        self.log = scrolledtext.ScrolledText(self.log_frame, bg="#1e1e2e", fg="#a6adc8",
                                                   font=("Consolas", 10), bd=0, highlightthickness=0,
                                                   state="disabled")
        self.log.pack(side="top", fill="both", expand=True, padx=10, pady=10)
        
        self.final_file = None
        self.running = False

    def browse_file(self):
        path = filedialog.askopenfilename(
            title="Select video file",
            filetypes=[("Video files", "*.mp4 *.mkv *.avi *.webm *.mov"),
                       ("All files", "*.*")]
        )
        if path:
            self.path_var.set(path)

    def _paste(self):
        try:
            text = self.root.clipboard_get()
            if self.entry.selection_present():
                self.entry.delete("sel.first", "sel.last")
            self.entry.insert("insert", text)
        except tk.TclError:
            pass
        return "break"

    def log_message(self, msg):
        self.log.configure(state="normal")
        self.log.insert("end", msg + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def start_dubbing(self):
        user_input = self.path_var.get().strip().strip('"')
        if not user_input:
            self.log_message("[!] Enter a file path or YouTube URL first.")
            return
        if self.running:
            self.log_message("[!] Already running, please wait.")
            return

        self.running = True
        self.start_btn.configure(state="disabled", bg="#585b70", text="Processing...")
        self.open_btn.pack_forget()
        self.final_file = None
        self.log_message("\n--- Запуск обробки ---\n")
        
        thread = threading.Thread(target=self.run_pipeline, args=(user_input,), daemon=True)
        thread.start()

    def run_pipeline(self, user_input):
        """Run the dubbing pipeline in a background thread, capturing output."""
        try:
            env = os.environ.copy()
            env["PYTHONUNBUFFERED"] = "1"
            
            process = subprocess.Popen(
                [sys.executable, os.path.join(SCRIPT_DIR, "dubbing_pipeline.py"), user_input],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                cwd=SCRIPT_DIR,
                env=env,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
            )

            # Read output line by line
            for line in iter(process.stdout.readline, ''):
                line = line.rstrip()
                if line:
                    if line.startswith("DONE! Saved: "):
                        self.final_file = line.replace("DONE! Saved: ", "").strip()
                    self.root.after(0, self.log_message, line)

            process.wait()

            if process.returncode == 0:
                self.root.after(0, self.log_message, "\n=== DONE! ===")
            else:
                self.root.after(0, self.log_message,
                                f"\n[!] Process exited with code {process.returncode}")
        except Exception as e:
            self.root.after(0, self.log_message, f"\n[!] Error: {e}")
        finally:
            self.root.after(0, self.finish)

    def finish(self):
        self.running = False
        self.start_btn.configure(state="normal", bg="#a6e3a1", text="Start Dubbing")
        if self.final_file and os.path.exists(self.final_file):
            self.open_btn.pack(pady=10)

    def open_file(self):
        if self.final_file and os.path.exists(self.final_file):
            if sys.platform == "win32":
                os.startfile(self.final_file)
            elif sys.platform == "darwin":
                subprocess.run(["open", self.final_file])
            else:
                subprocess.run(["xdg-open", self.final_file])


if __name__ == "__main__":
    root = tk.Tk()
    app = DubberApp(root)
    root.mainloop()
