import threading, queue, time, os
from datetime import datetime
import cv2
import numpy as np
from pypylon import pylon

# ================= USER CONFIG =================
NUM_IMAGES = 5000             # total images to capture
QUEUE_MAXSIZE = 5000           # RAM buffer (frames)
WATCHDOG_INTERVAL = 2.0       # seconds
PIXEL_FORMAT = "Mono8"        # or "Mono12", "BayerRG8", etc.
FPS_TARGET = 1040.0           # desired FPS
SAVE_FORMAT = ".npy"         # output file format npy,tiff, png .jpg,raw etc. default is npy
SAVE_DIR_BASE = "recordings"  # base output directory
SHOW_WARNINGS = True          # print warnings if queue >80%
# =================================================

# === Setup output directory ===
timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
save_dir = os.path.join(SAVE_DIR_BASE, f"session_{timestamp}")
os.makedirs(save_dir, exist_ok=True)
print(f"[INFO] Saving {NUM_IMAGES} images to: {save_dir}")

# === Initialize camera ===
camera = pylon.InstantCamera(pylon.TlFactory.GetInstance().CreateFirstDevice())
camera.Open()

# --- Camera-side configuration (for zero frame loss) ---
camera.AcquisitionMode.SetValue("Continuous")
camera.TriggerMode.SetValue("Off")                        # Free-run
camera.ExposureAuto.SetValue("Off")                       # Stable exposure timing
camera.PixelFormat.SetValue(PIXEL_FORMAT)
try: camera.StreamBufferHandlingMode.SetValue("OldestFirst")
except: pass
camera.DeviceLinkThroughputLimitMode.SetValue("Off")      # Max throughput

try:
    camera.AcquisitionFrameRateEnable.SetValue(True)
    camera.AcquisitionFrameRate.SetValue(FPS_TARGET)
except Exception:
    pass

camera.MaxNumBuffer = 99999
# camera.GevStreamChannelSelector.SetValue("StreamChannel0")
# camera.GevStreamChannelMode.SetValue("Auto")

# --- Prepare converter ---
converter = pylon.ImageFormatConverter()
converter.OutputPixelFormat = pylon.PixelType_Mono8
converter.OutputBitAlignment = pylon.OutputBitAlignment_MsbAligned

# === Thread communication ===
frame_queue = queue.Queue(maxsize=QUEUE_MAXSIZE)
stop_event = threading.Event()
frame_counter = 0
fps_lock = threading.Lock()
last_block_id = None
start_time = time.time()
frames_captured = 0

# ========== THREAD 1: Saver Thread ==========
def saver_thread():
    while not stop_event.is_set() or not frame_queue.empty():
        try:
            idx, frame, frame_id = frame_queue.get(timeout=0.1)
        except queue.Empty:
            continue

        if SAVE_FORMAT.lower() in [".png", ".tiff", ".tif", ".bmp", ".jpg"]:
            filename = os.path.join(save_dir, f"frame_{idx:06d}{SAVE_FORMAT}")
            cv2.imwrite(filename, frame)
        elif SAVE_FORMAT.lower() == ".npy":
            np.save(os.path.join(save_dir, f"frame_{idx:06d}.npy"), frame)
        elif SAVE_FORMAT.lower() == ".raw":
            frame.tofile(f"frame_{idx:06d}")  # Fastest possible raw write    
        else:
            # Fallback: Save as .npy to ensure data isn’t lost
            print(f"[WARNING] Unsupported format '{SAVE_FORMAT}'. Saving as .npy instead.")
            np.save(os.path.join(save_dir, f"frame_{idx:06d}.npy"), frame)


        frame_queue.task_done()

# ========== THREAD 2: Watchdog + FPS Monitor ==========
def watchdog_thread():
    last_time = time.time()
    last_count = 0
    while not stop_event.is_set():
        time.sleep(WATCHDOG_INTERVAL)
        with fps_lock:
            current_count = frame_counter
        dt = time.time() - last_time
        live_fps = (current_count - last_count) / dt if dt > 0 else 0
        last_count = current_count
        last_time = time.time()

        used = frame_queue.qsize()
        perc = 100.0 * used / frame_queue.maxsize
        print(f"[WATCHDOG] Queue: {used}/{frame_queue.maxsize} ({perc:.1f}%) | Live FPS: {live_fps:.1f}")
        if SHOW_WARNINGS and perc > 80:
            print("[WARNING] Queue >80% full – disk may be lagging.")

# ========== MAIN THREAD: Camera Capture ==========
t_saver = threading.Thread(target=saver_thread, daemon=True)
t_watchdog = threading.Thread(target=watchdog_thread, daemon=True)
t_saver.start()
t_watchdog.start()

camera.StartGrabbing(pylon.GrabStrategy_OneByOne)
print("[INFO] Acquisition started...")

try:
    while camera.IsGrabbing() and frames_captured < NUM_IMAGES:
        grabResult = camera.RetrieveResult(5000, pylon.TimeoutHandling_ThrowException)
        if grabResult.GrabSucceeded():
            frame_id = grabResult.BlockID
            if last_block_id is not None and frame_id != last_block_id + 1:
                print(f"[WARNING] Dropped frame between {last_block_id} and {frame_id}")
            last_block_id = frame_id

            img = converter.Convert(grabResult).GetArray()

            # Put in queue (blocking, ensures no frame lost)
            frame_queue.put((frames_captured, img, frame_id))
            with fps_lock:
                frame_counter += 1
            frames_captured += 1

        grabResult.Release()

except KeyboardInterrupt:
    print("[INFO] Interrupted by user.")

finally:
    stop_event.set()
    camera.StopGrabbing()
    camera.Close()
    frame_queue.join()  # Wait until all frames saved

end_time = time.time()
duration = end_time - start_time
fps_measured = frames_captured / duration if duration > 0 else 0

print("\n========== FINAL REPORT ==========")
print(f"Frames captured: {frames_captured}")
print(f"Total time: {duration:.2f} s")
print(f"Average FPS: {fps_measured:.2f}")
print(f"Saved to: {save_dir}")
print("===================================")
