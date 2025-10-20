import tkinter as tk
from tkinter import Label, scrolledtext
from PIL import Image, ImageTk
from pypylon import pylon
import cv2
import numpy as np
import threading
import sys
import io
import time
import threading, queue, time, os
from datetime import datetime
import cv2
import configparser
import subprocess
import pyautogui


pyautogui.FAILSAFE = False

# == SET WORKING DIRECTORY (directory should have Stream2Disk.exe) == 
# == also data from DAQ will be saved here ==
FILEPATH = "E:\\lakshya codes\\DAQ trial"
os.chdir(FILEPATH)

# ================= USER CONFIG =================
NUM_IMAGES = 10000              # total images to capture
QUEUE_MAXSIZE = 10000           # RAM buffer (frames)
WATCHDOG_INTERVAL = 2.0         # seconds
PIXEL_FORMAT = "Mono8"          # or "Mono12", "BayerRG8", etc.
EXPOSURE_TIME = 60              # Exposure time (µs)
FPS_TARGET = 1040.0             # desired FPS
IMAGE_WIDTH = 320               # ROI width
IMAGE_HEIGHT = 512              # ROI height
OFFSET_X = 0
OFFSET_Y = 0
SAVE_FORMAT = ".npy"            # output file format
SAVE_DIR_BASE = "IMAGES"        # base output directory
FOLDER_NAME = "CAPTURE"
FILE_NAME = "frame"
SHOW_WARNINGS = True            # print warnings if queue >80%
BASE_FILENAME_DATA = "data 2sec delay.dat"       # Base filename for data file

IMAGE_UPDATE_INTERVAL = 100        # ms
# ==============================================

#GET UNIQUE FILENAME FOR DATA FILE

def get_unique_filename(filename):
    """Generate a unique filename by adding an index if file already exists."""
    if not os.path.exists(filename):
        return filename

    name, ext = os.path.splitext(filename)
    counter = 1
    new_filename = f"{name}_{counter}{ext}"
    while os.path.exists(new_filename):
        counter += 1
        new_filename = f"{name}_{counter}{ext}"
    return new_filename


# Generate a unique filename for data file 
OUTPUT_FILENAME_DATA= get_unique_filename(BASE_FILENAME_DATA)

# === Setup output directory ===
timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
save_dir = os.path.join(SAVE_DIR_BASE, f"{FOLDER_NAME}_{timestamp}")
os.makedirs(save_dir, exist_ok=True)
#print("[INFO] Will save images to: ")

# --- Redirect print() to Tkinter Text Box ---
class TextRedirector(io.StringIO):
    def __init__(self, text_widget):
        super().__init__()
        self.text_widget = text_widget

    def write(self, s):
        self.text_widget.insert(tk.END, s)
        self.text_widget.see(tk.END)
        self.text_widget.update_idletasks()

    def flush(self):
        pass


# --- Main Application ---
class BaslerCameraApp:
    def __init__(self, root):
        #create GUI elements

        self.root = root
        self.root.title("Basler Live Viewer (Threaded Grab)")
        self.root.geometry("900x700") # extra width for console

        # --- Image Display ---
        self.image_label = Label(root, bg="blue")
        self.image_label.pack(expand=True, fill="both")

        # --- Console Box ---
        self.console_box = scrolledtext.ScrolledText(root, height=10, bg="#111", fg="#0f0", insertbackground="white")
        self.console_box.pack(fill="x", padx=10, pady=5)
        sys.stdout = TextRedirector(self.console_box)

        # --- Buttons ---
        btn_frame = tk.Frame(root)
        btn_frame.pack(side="bottom", pady=10)
        self.start_btn = tk.Button(btn_frame, text="Start Camera", command=self.start_camera)
        self.start_btn.pack(side="left", padx=5)
        self.stop_btn = tk.Button(btn_frame, text="Stop Camera", command=self.stop_camera)
        self.stop_btn.pack(side="left", padx=5)
        self.quit_btn = tk.Button(btn_frame, text="Quit", command=self.quit_app)
        self.quit_btn.pack(side="left", padx=5)

        # --- Camera Setup ---
        # self.camera = None
        # self.converter = pylon.ImageFormatConverter()
        # self.converter.OutputPixelFormat = pylon.PixelType_BGR8packed
        # self.converter.OutputBitAlignment = pylon.OutputBitAlignment_MsbAligned

        self.running = False
        self.update_interval = IMAGE_UPDATE_INTERVAL  # ms (display update rate)
        self.frame_lock = threading.Lock()
        # self.latest_frame = None
        # self.grab_thread = None



    # ---------------- Live Display Thread ----------------
    def camera_grab_loop(self):
        """Background thread: continuously grabs latest frame."""
        print("[INFO] Live Display thread started.")
        while self.running and self.camera.IsGrabbing():
            grab_result = self.camera.RetrieveResult(5000, pylon.TimeoutHandling_Return)
            if grab_result.GrabSucceeded():
                image = self.converter.Convert(grab_result)
                frame = image.GetArray()
                with self.frame_lock:
                    self.latest_frame = frame  # Store latest frame safely
            grab_result.Release()
        print("[INFO] Live Display thread stopped.")
    
    
    
    def start_camera(self):
        if self.running:
            print("[INFO] Camera already running.")
            return
        try:
                
            # === Initialize camera ===
            self.camera = pylon.InstantCamera(pylon.TlFactory.GetInstance().CreateFirstDevice())
            self.camera.Open()
            # Apply settings

            
            # --- Camera-side configuration (for zero frame loss) ---
            self.camera.AcquisitionMode.SetValue("Continuous")
            self.camera.TriggerMode.SetValue("Off")                        # Free-run
            self.camera.ExposureAuto.SetValue("Off")                       # Stable exposure timing
            self.camera.PixelFormat.SetValue(PIXEL_FORMAT)
            try: self.camera.StreamBufferHandlingMode.SetValue("OldestFirst")
            except: pass
            self.camera.DeviceLinkThroughputLimitMode.SetValue("Off")      # Max throughput

            try:
                self.camera.AcquisitionFrameRateEnable.SetValue(True)
                self.camera.AcquisitionFrameRate.SetValue(FPS_TARGET)
            except Exception:
                pass

            # === Exposure & acquisition setup ===
            self.camera.ExposureAuto.SetValue("Off")
            self.camera.ExposureTime.SetValue(EXPOSURE_TIME)

            # Ensure ROI fits within limits
            max_w, max_h = self.camera.Width.Max, self.camera.Height.Max
            image_width = min(IMAGE_WIDTH, max_w)
            image_height = min(IMAGE_HEIGHT, max_h)
            self.camera.Width.SetValue(image_width)
            self.camera.Height.SetValue(image_height)
            self.camera.OffsetX.SetValue(OFFSET_X)
            self.camera.OffsetY.SetValue(OFFSET_Y)
            print(f"[INFO] ROI: {image_width}x{image_height}")

            
            # === Configure trigger output (Line3 = ExposureActive) (DATA SAVED BY DAQ CARD) ===
            try:

                self.camera.LineSelector.SetValue("Line3")
                self.camera.LineMode.SetValue("Output")
                self.camera.LineSource.SetValue("ExposureActive")
                self.camera.LineSource.SetValue("Off")  #OFF for now will activate when we start saving images.

                print("[INFO] Line3 configured as ExposureActive output.")
            except Exception:
                print("[WARNING] Could not configure Line3 trigger output.")

            self.camera.MaxNumBuffer = 99999

                # === Image converter ===
            converter = pylon.ImageFormatConverter()
            if "12" in PIXEL_FORMAT or "10" in PIXEL_FORMAT:
                converter.OutputPixelFormat = pylon.PixelType_Mono16
            else:
                converter.OutputPixelFormat = pylon.PixelType_Mono8
            converter.OutputBitAlignment = pylon.OutputBitAlignment_MsbAligned

            self.running = True

            # Start grabbing thread
            self.grab_thread = threading.Thread(target=self.camera_grab_loop, daemon=True)
            self.grab_thread.start()

            # Start GUI update loop
            self.update_display()
            print("[INFO] Camera started.")

            


        except Exception as e:
            print(f"[ERROR] Could not start camera: {e}")
       

    def stop_camera(self):
        if self.running:
            self.running = False
            if self.camera and self.camera.IsGrabbing():
                self.camera.StopGrabbing()
                self.camera.Close()
            print("[INFO] Camera stopped.")

    
    def quit_app(self):
        self.stop_camera()
        self.root.destroy()

        # ---------------- Display Loop ----------------
    def update_frame(self):
        if self.running and self.camera.IsGrabbing():
            grab_result = self.camera.RetrieveResult(5000, pylon.TimeoutHandling_Return)
            if grab_result.GrabSucceeded():
                image = self.converter.Convert(grab_result)
                img = image.GetArray()

                # Convert to RGB for display
                img_rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
                im_pil = Image.fromarray(img_rgb)
                im_pil.thumbnail((900, 600), Image.LANCZOS)

                # Convert to Tkinter image
                imgtk = ImageTk.PhotoImage(image=im_pil)
                self.image_label.imgtk = imgtk
                self.image_label.configure(image=imgtk)

            grab_result.Release()

        # Schedule next frame
        self.root.after(self.update_interval, self.update_frame)
        
            
        
    # # === Thread communication ===
    # frame_queue = queue.Queue(maxsize=QUEUE_MAXSIZE)
    # stop_event = threading.Event()
    # frame_counter = 0
    # fps_lock = threading.Lock()
    # last_block_id = None
    # start_time = time.time()
    # frames_captured = 0

    # def saver_thread():
    #     while not stop_event.is_set() or not frame_queue.empty():
    #         try:
    #             idx, frame, frame_id = frame_queue.get(timeout=0.1)
    #         except queue.Empty:
    #             continue

    #         if SAVE_FORMAT.lower() in [".png", ".tiff", ".tif", ".bmp", ".jpg"]:
    #             filename = os.path.join(save_dir, f"frame_{idx:06d}{SAVE_FORMAT}")
    #             cv2.imwrite(filename, frame)
    #         elif SAVE_FORMAT.lower() == ".npy":
    #             np.save(os.path.join(save_dir, f"frame_{idx:06d}.npy"), frame)
    #         elif SAVE_FORMAT.lower() == ".raw":
    #             frame.tofile(f"frame_{idx:06d}")  # Fastest possible raw write    
    #         else:
    #             # Fallback: Save as .npy to ensure data isn’t lost
    #             print(f"[WARNING] Unsupported format '{SAVE_FORMAT}'. Saving as .npy instead.")
    #             np.save(os.path.join(save_dir, f"frame_{idx:06d}.npy"), frame)
                
    #         frame_queue.task_done()


    # # ========== THREAD 2: Watchdog + FPS Monitor ==========
    # def watchdog_thread():
    #     last_time = time.time()
    #     last_count = 0
    #     while not stop_event.is_set():
    #         time.sleep(WATCHDOG_INTERVAL)
    #         with fps_lock:
    #             current_count = frame_counter
    #         dt = time.time() - last_time
    #         live_fps = (current_count - last_count) / dt if dt > 0 else 0
    #         last_count = current_count
    #         last_time = time.time()

    #         used = frame_queue.qsize()
    #         perc = 100.0 * used / frame_queue.maxsize
    #         print(f"[WATCHDOG] Progress: {current_count} / {NUM_IMAGES} Queue: {used}/{frame_queue.maxsize} ({perc:.1f}%) | Live FPS: {live_fps:.1f}",end="\r",flush=True)
    #         if SHOW_WARNINGS and perc > 80:
    #             print("[WARNING] Queue >80% full – disk may be lagging.")



# ---------------- MAIN ----------------
if __name__ == "__main__":
    root = tk.Tk()
    app = BaslerCameraApp(root)
    root.mainloop()

