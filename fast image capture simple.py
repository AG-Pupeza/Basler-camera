import os
import cv2
import time
from datetime import datetime
from pypylon import pylon
import threading


# ------------------- USER SETTINGS -------------------
num_images = 5000            # Number of frames to capture
exposure_time_us = 100          # Exposure time (µs)
target_fps = 1040               # Desired FPS
pixel_format = "Mono8"          # Mono8, Mono12, Mono12p, etc.
image_width = 320               # ROI width
image_height = 512              # ROI height
base_folder = "captures"        # Root folder
base_filename = "frame"         # File name prefix
save_as_tiff = True             # Save images as .tiff
use_compression = False         # LZW compression (lossless)
fps_update_interval = 2.0       # Seconds between FPS print updates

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

# === buffer handling to make sure no frames are dropped then set desired FPS ===

try: camera.StreamBufferHandlingMode.SetValue("OldestFirst")
except: pass
camera.AcquisitionFrameRateEnable.SetValue(True)
camera.AcquisitionFrameRate.SetValue(target_fps)


try:
    camera.DeviceLinkThroughputLimitMode.SetValue("Off")
except Exception:
    pass

# === Image converter ===
converter = pylon.ImageFormatConverter()
converter.OutputPixelFormat = (
    pylon.PixelType_Mono16 if "12" in pixel_format or "10" in pixel_format else pylon.PixelType_Mono8
)
converter.OutputBitAlignment = pylon.OutputBitAlignment_MsbAligned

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


# === Start acquisition ===
camera.MaxNumBuffer = 99999
camera.StartGrabbing(pylon.GrabStrategy_OneByOne)

print(f"[INFO] Starting acquisition for {num_images} frames...")
start_time = time.time()

frame_count = 0
params = [cv2.IMWRITE_TIFF_COMPRESSION, 1] if use_compression else []

while camera.IsGrabbing() and frame_count < num_images:
    grabResult = camera.RetrieveResult(5000, pylon.TimeoutHandling_ThrowException)
    if grabResult.GrabSucceeded():
        img = converter.Convert(grabResult).GetArray()
        grabResult.Release()

        filename = os.path.join(
            save_dir,
            f"{base_filename}_{frame_count:04d}.tiff" if save_as_tiff else f"{base_filename}_{frame_count:04d}.png"
        )
        cv2.imwrite(filename, img, params)
        frame_count += 1
        frame_counter[0] += 1
        # print("[LIVE] FPS reported by camera = ",camera.ResultingFrameRateAbs.GetValue())

camera.StopGrabbing()

hw_fps = 0.0
try:
    hw_fps = camera.ResultingFrameRate.GetValue()
except Exception:
    pass

camera.Close()

stop_flag.set()
monitor_thread.join(timeout=1)

elapsed = time.time() - start_time


print("\n[INFO] Capture complete.")
print(f"       Frames captured: {frame_count}")
print(f"       Duration: {elapsed:.3f} s")
print(f"       Average FPS (measured): {frame_count / elapsed:.1f}")
if hw_fps > 0:
    print(f"       Reported by camera: {hw_fps:.2f} fps")
    
print(f"       Saved to: {save_dir}")


