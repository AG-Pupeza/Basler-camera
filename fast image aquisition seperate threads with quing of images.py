import os
import time
import cv2
import threading
import queue
from datetime import datetime
from pypylon import pylon

# ===================== USER SETTINGS =====================
num_images = 5000
exposure_time_us = 60        # 1 ms exposure
target_fps = 1040
pixel_format = "Mono8"
image_width = 320
image_height = 512
base_folder = "captures"
base_filename = "frame"
save_as_tiff = True
max_queue_size = 500           # max images buffered in RAM
monitor_interval = 2.0         # seconds
# ==========================================================

# === Setup folder ===
timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
save_dir = os.path.join(base_folder, f"capture_{timestamp}")
os.makedirs(save_dir, exist_ok=True)

# === Initialize camera ===
camera = pylon.InstantCamera(pylon.TlFactory.GetInstance().CreateFirstDevice())
camera.Open()

camera.PixelFormat.SetValue(pixel_format)
camera.ExposureAuto.SetValue("Off")
camera.ExposureTime.SetValue(exposure_time_us)
camera.AcquisitionMode.SetValue("Continuous")
camera.TriggerMode.SetValue("Off")

try:
    camera.AcquisitionFrameRateEnable.SetValue(True)
    camera.AcquisitionFrameRate.SetValue(target_fps)
except Exception:
    pass

# ROI
max_w, max_h = camera.Width.Max, camera.Height.Max
camera.Width.SetValue(min(image_width, max_w))
camera.Height.SetValue(min(image_height, max_h))
camera.OffsetX.SetValue(0)
camera.OffsetY.SetValue(0)

# Converter
converter = pylon.ImageFormatConverter()
converter.OutputPixelFormat = (
    pylon.PixelType_Mono16 if "12" in pixel_format or "10" in pixel_format else pylon.PixelType_Mono8
)
converter.OutputBitAlignment = pylon.OutputBitAlignment_MsbAligned

# Shared queue for images
frame_queue = queue.Queue(maxsize=max_queue_size)
stop_event = threading.Event()
frame_counter = 0
lock = threading.Lock()

# ==========================================================
# --- Thread 1: Saver Thread ---
# ==========================================================
def saver_thread():
    while not stop_event.is_set() or not frame_queue.empty():
        try:
            idx, img = frame_queue.get(timeout=0.1)
        except queue.Empty:
            continue
        filename = os.path.join(save_dir, f"{base_filename}_{idx:06d}.tiff")
        cv2.imwrite(filename, img)
        frame_queue.task_done()

# ==========================================================
# --- Thread 2: FPS Monitor Thread ---
# ==========================================================
def monitor_thread():
    prev_count = 0
    prev_time = time.time()
    while not stop_event.is_set():
        time.sleep(monitor_interval)
        with lock:
            current_count = frame_counter
        elapsed = time.time() - prev_time
        fps = (current_count - prev_count) / elapsed
        print(f"[INFO] Captured {current_count} frames total | ~{fps:.1f} fps")
        prev_count = current_count
        prev_time = time.time()

# ==========================================================
# --- Start Threads ---
# ==========================================================
saver = threading.Thread(target=saver_thread, daemon=True)
monitor = threading.Thread(target=monitor_thread, daemon=True)
saver.start()
monitor.start()

# ==========================================================
# --- Main Acquisition Loop ---
# ==========================================================
print(f"[INFO] Starting acquisition for {num_images} frames...")
camera.StartGrabbing(pylon.GrabStrategy_OneByOne)
start_time = time.time()

while camera.IsGrabbing() and frame_counter < num_images:
    grabResult = camera.RetrieveResult(5000, pylon.TimeoutHandling_ThrowException)
    if grabResult.GrabSucceeded():
        img = converter.Convert(grabResult).GetArray()
        with lock:
            idx = frame_counter
            frame_counter += 1
        try:
            frame_queue.put_nowait((idx, img))
        except queue.Full:
            pass  # Could optionally drop or handle overflow here
    grabResult.Release()

# ==========================================================
# --- Shutdown ---
# ==========================================================
stop_event.set()
saver.join(timeout=5.0)
monitor.join(timeout=2.0)
camera.StopGrabbing()
camera.Close()

elapsed = time.time() - start_time
print("\n[INFO] Capture complete.")
print(f"       Frames captured: {frame_counter}")
print(f"       Duration: {elapsed:.3f} s")
print(f"       Average FPS: {frame_counter / elapsed:.1f}")
print(f"       Saved to: {save_dir}")
