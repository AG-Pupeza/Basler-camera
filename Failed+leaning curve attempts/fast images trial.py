import os
import cv2
import time
import threading
from datetime import datetime
from pypylon import pylon
import numpy as np

# ------------------- USER SETTINGS -------------------
num_images = 80000              # Total number of frames to capture
exposure_time_us = 100          # Exposure time (µs)
target_fps = 1040               # Desired FPS
pixel_format = "Mono8"          # Mono8, Mono12, Mono12p, etc.
image_width = 320               # ROI width
image_height = 512              # ROI height
base_folder = "captures"        # Root folder
base_filename = "frame"         # File name prefix
save_as_tiff = True             # Save images as .tiff
use_compression = False         # LZW compression (lossless)
fps_update_interval = 1.0       # Seconds between FPS print updates
# ------------------------------------------------------

# === Create timestamped folder ===
timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
save_dir = os.path.join(base_folder, f"capture_{timestamp}")
os.makedirs(save_dir, exist_ok=True)

# === Initialize camera ===
camera = pylon.InstantCamera(pylon.TlFactory.GetInstance().CreateFirstDevice())
camera.Open()
print(f"[INFO] Using camera: {camera.GetDeviceInfo().GetModelName()}")

# === Configure pixel format and ROI ===
try:
    camera.PixelFormat.SetValue(pixel_format)
except Exception as e:
    print(f"[WARNING] Could not set pixel format: {e}")

max_w, max_h = camera.Width.Max, camera.Height.Max
image_width = min(image_width, max_w)
image_height = min(image_height, max_h)
camera.Width.SetValue(image_width)
camera.Height.SetValue(image_height)
camera.OffsetX.SetValue(0)
camera.OffsetY.SetValue(0)

# === Exposure & acquisition setup ===
camera.ExposureAuto.SetValue("Off")
camera.ExposureTime.SetValue(exposure_time_us)
camera.AcquisitionMode.SetValue("Continuous")
camera.TriggerMode.SetValue("Off")

try:
    camera.AcquisitionFrameRateEnable.SetValue(True)
    camera.AcquisitionFrameRate.SetValue(target_fps)
except Exception:
    pass

try:
    camera.DeviceLinkThroughputLimitMode.SetValue("Off")
except Exception:
    pass

print(f"[INFO] Fast acquisition enabled:")
print(f"       Exposure = {camera.ExposureTime.GetValue()} µs")
print(f"       Target FrameRate = {camera.ResultingFrameRate.GetValue():.2f} FPS")

# === Image converter ===
converter = pylon.ImageFormatConverter()
converter.OutputPixelFormat = (
    pylon.PixelType_Mono16 if "12" in pixel_format or "10" in pixel_format else pylon.PixelType_Mono8
)
converter.OutputBitAlignment = pylon.OutputBitAlignment_MsbAligned

# === Allocate RAM buffer ===
print(f"[INFO] Allocating RAM buffer for {num_images} frames of {image_width}x{image_height}...")
dtype = np.uint16 if "12" in pixel_format or "10" in pixel_format else np.uint8
buffer = np.zeros((num_images, image_height, image_width), dtype=dtype)
print(f"[INFO] RAM usage ≈ {buffer.nbytes / (1024 ** 2):.1f} MB")

# === Shared variables for monitor ===
frame_counter = [0]
stop_flag = threading.Event()
start_time = time.time()

# === Non-blocking FPS monitor thread ===
def fps_monitor():
    prev_count = 0
    prev_time = time.time()
    while not stop_flag.is_set():
        time.sleep(fps_update_interval)
        now = time.time()
        count_now = frame_counter[0]
        fps_inst = (count_now - prev_count) / (now - prev_time)
        print(f"[LIVE] {count_now}/{num_images} frames | {fps_inst:.1f} fps")
        prev_count, prev_time = count_now, now

# Start FPS monitor (separate thread)
monitor_thread = threading.Thread(target=fps_monitor, daemon=True)
monitor_thread.start()

# === Start grabbing ===
camera.MaxNumBuffer = 99999
camera.StartGrabbing(pylon.GrabStrategy_LatestImageOnly)
print(f"[INFO] Starting acquisition for {num_images} frames (RAM buffered)...")

while camera.IsGrabbing() and frame_counter[0] < num_images:
    grabResult = camera.RetrieveResult(5000, pylon.TimeoutHandling_ThrowException)
    if grabResult.GrabSucceeded():
        img = converter.Convert(grabResult).GetArray()
        grabResult.Release()
        buffer[frame_counter[0]] = img
        frame_counter[0] += 1

camera.StopGrabbing()
achieved_fps = camera.ResultingFrameRate.GetValue()
print(f"[INFO] Achieved FrameRate read by camera = {achieved_fps:.2f} FPS")
camera.Close()

stop_flag.set()
monitor_thread.join(timeout=1)

elapsed_capture = time.time() - start_time
print("\n[INFO] Acquisition complete.")
print(f"       Frames captured: {frame_counter[0]}")
print(f"       Duration: {elapsed_capture:.3f} s")
print(f"       Average capture FPS: {frame_counter[0] / elapsed_capture:.1f}")

# === Save to disk (post-capture) ===
print("\n[INFO] Writing frames to disk (post-capture)...")
save_start = time.time()

params = [cv2.IMWRITE_TIFF_COMPRESSION, 1] if use_compression else []
for i in range(frame_counter[0]):
    filename = os.path.join(
        save_dir,
        f"{base_filename}_{i:04d}.tiff" if save_as_tiff else f"{base_filename}_{i:04d}.png"
    )
    cv2.imwrite(filename, buffer[i], params)

elapsed_save = time.time() - save_start
print(f"[INFO] Saving complete in {elapsed_save:.2f} s")
print(f"[INFO] Total process time: {elapsed_capture + elapsed_save:.2f} s")
print(f"[INFO] Images saved to: {save_dir}")
