# -*- coding: utf-8 -*-
"""
Created on Wed Oct 22 13:50:50 2025

@author: SomethingWithLasers
"""

# -*- coding: utf-8 -*-
"""
Created on Mon Oct 20 13:55:52 2025

@author: maintenance
"""

# -*- coding: utf-8 -*-
"""
Created on Mon Oct 20 13:32:43 2025
Modified: Camera-only version (no DAQ integration)
"""

import threading, queue, time, os
from datetime import datetime
import cv2
import numpy as np
from pypylon import pylon

# == SET WORKING DIRECTORY ==
FILEPATH = r"E:\microfluidicsbackupaarya\basler test\test 1"
os.chdir(FILEPATH)

# ================= USER CONFIG =================
RECORD_DURATION =300
QUEUE_MAXSIZE = 300000
WATCHDOG_INTERVAL = 2.0
PIXEL_FORMAT = "Mono8"
EXPOSURE_TIME = 100
FPS_TARGET = 1040.0
IMAGE_WIDTH = 320
IMAGE_HEIGHT = 512
OFFSET_X = 0
OFFSET_Y = 0
SAVE_FORMAT = ".npy"
SAVE_DIR_BASE = "IMAGES"
FOLDER_NAME = "CAPTURE"
FILE_NAME = "frame"
SHOW_WARNINGS = True
# =================================================

# === Setup output directory ===
timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
save_dir = os.path.join(SAVE_DIR_BASE, f"{FOLDER_NAME}_{timestamp}")
os.makedirs(save_dir, exist_ok=True)
#print(f"[INFO] Saving {NUM_IMAGES} images to: {save_dir}")

# === Initialize camera ===
camera = pylon.InstantCamera(pylon.TlFactory.GetInstance().CreateFirstDevice())
camera.Open()

# --- Camera configuration ---
camera.AcquisitionMode.SetValue("Continuous")
camera.TriggerMode.SetValue("Off")
camera.ExposureAuto.SetValue("Off")
camera.PixelFormat.SetValue(PIXEL_FORMAT)
try:
    camera.StreamBufferHandlingMode.SetValue("OldestFirst")
except:
    pass
camera.DeviceLinkThroughputLimitMode.SetValue("Off")

try:
    camera.AcquisitionFrameRateEnable.SetValue(True)
    camera.AcquisitionFrameRate.SetValue(FPS_TARGET)
except Exception:
    pass

camera.ExposureTime.SetValue(EXPOSURE_TIME)
print("[INFO] Camera FPS setting:", camera.AcquisitionFrameRate.GetValue())
print("[INFO] Resulting frame rate:", camera.ResultingFrameRate.GetValue())


# Ensure ROI fits within limits
max_w, max_h = camera.Width.Max, camera.Height.Max
camera.Width.SetValue(min(IMAGE_WIDTH, max_w))
camera.Height.SetValue(min(IMAGE_HEIGHT, max_h))
camera.OffsetX.SetValue(OFFSET_X)
camera.OffsetY.SetValue(OFFSET_Y)
print(f"[INFO] ROI: {camera.Width.GetValue()}x{camera.Height.GetValue()}")

# === Image converter ===
converter = pylon.ImageFormatConverter()
converter.OutputPixelFormat = (
    pylon.PixelType_Mono16 if "12" in PIXEL_FORMAT or "10" in PIXEL_FORMAT else pylon.PixelType_Mono8
)
converter.OutputBitAlignment = pylon.OutputBitAlignment_MsbAligned

# === Thread communication ===
frame_queue = queue.Queue(maxsize=QUEUE_MAXSIZE) #memory buffer that lives entirely in RAM
stop_event = threading.Event()
frame_counter = 0
frames_captured = 0
fps_lock = threading.Lock()
last_block_id = None
start_time = time.time()

# ========== Saver Thread ==========
def saver_thread():
    while not stop_event.is_set() or not frame_queue.empty():
        try:
            idx, frame = frame_queue.get(timeout=0.1)
        except queue.Empty:
            continue

        if SAVE_FORMAT.lower() in [".png", ".tiff", ".tif", ".bmp", ".jpg"]:
            cv2.imwrite(os.path.join(save_dir, f"{FILE_NAME}_{idx:06d}{SAVE_FORMAT}"), frame)
        elif SAVE_FORMAT.lower() == ".npy":
            np.save(os.path.join(save_dir, f"{FILE_NAME}_{idx:06d}.npy"), frame)
        else:
            print(f"[WARNING] Unsupported format '{SAVE_FORMAT}'. Saving as .npy instead.")
            np.save(os.path.join(save_dir, f"{FILE_NAME}_{idx:06d}.npy"), frame)

        frame_queue.task_done()

# ========== Watchdog Thread ==========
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
        elapsed = time.time() - start_time
        print(f"[WATCHDOG] Time: {elapsed:.1f}/{RECORD_DURATION:.1f}s | Frames: {current_count} | Queue: {used}/{frame_queue.maxsize} ({perc:.1f}%) | Live FPS: {live_fps:.1f}")
        if SHOW_WARNINGS and perc > 95:
            print("\n[WARNING] Queue >95% full – disk may be lagging.")

# ========== MAIN CAPTURE LOOP ==========
t_saver = threading.Thread(target=saver_thread, daemon=True)
t_watchdog = threading.Thread(target=watchdog_thread, daemon=True)
t_saver.start()
t_watchdog.start()

camera.StartGrabbing(pylon.GrabStrategy_OneByOne)
print("[INFO] Acquisition started...")

try:
    while camera.IsGrabbing() and (time.time() - start_time) < RECORD_DURATION:
        grabResult = camera.RetrieveResult(5000, pylon.TimeoutHandling_ThrowException)
        if grabResult.GrabSucceeded():
            img = grabResult.Array
            frame_queue.put((frames_captured, img))
            with fps_lock:
                frame_counter += 1
            frames_captured += 1
        grabResult.Release()
        
except KeyboardInterrupt:
    print("\n[INFO] Interrupted by user.")

finally:
    stop_event.set()
    camera.StopGrabbing()
    camera.Close()
    frame_queue.join()

end_time = time.time()
duration = end_time - start_time
fps_measured = frames_captured / duration if duration > 0 else 0


print("\n========== FINAL REPORT ==========")
print(f"Frames captured: {frames_captured}")
print(f"Total time: {duration:.2f} s")
print(f"Average FPS: {fps_measured:.2f}")
print(f"Saved to: {save_dir}")
print("===================================")
