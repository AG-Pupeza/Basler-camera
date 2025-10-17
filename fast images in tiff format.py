from pypylon import pylon
import cv2
import os
import time
from datetime import datetime

# === USER PARAMETERS ===
num_images = 2000                  # Number of still images to capture
exposure_time_us = 2000            # Exposure time (µs)
target_fps = 1024                  # Desired frame rate (Hz)
base_folder = "captured_frames"    # Root folder for all captures
base_filename = "frame"            # Base name for image files

# --- Image format & ROI settings ---
pixel_format = "Mono8"             # "Mono8", "Mono10", "Mono12", etc.
image_width = 320
image_height = 240
offset_x = 0
offset_y = 0
# ===============================

# --- Create timestamped subfolder ---
timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
save_folder = os.path.join(base_folder, f"capture_{timestamp}")
os.makedirs(save_folder, exist_ok=True)

# --- Initialize camera ---
camera = pylon.InstantCamera(pylon.TlFactory.GetInstance().CreateFirstDevice())
camera.Open()

# --- Pixel format ---
try:
    camera.PixelFormat.SetValue(pixel_format)
    print(f"[INFO] Pixel format set to: {pixel_format}")
except Exception as e:
    print(f"[WARNING] Could not set pixel format '{pixel_format}': {e}")
    print(f"[INFO] Using default: {camera.PixelFormat.GetValue()}")

# --- ROI configuration ---
max_width = camera.Width.Max
max_height = camera.Height.Max
image_width = min(image_width, max_width)
image_height = min(image_height, max_height)
offset_x = min(offset_x, max_width - image_width)
offset_y = min(offset_y, max_height - image_height)

camera.CenterX.SetValue(False)
camera.CenterY.SetValue(False)
camera.OffsetX.SetValue(offset_x)
camera.OffsetY.SetValue(offset_y)
camera.Width.SetValue(image_width)
camera.Height.SetValue(image_height)

print(f"[INFO] ROI set: width={image_width}, height={image_height}, "
      f"offsetX={offset_x}, offsetY={offset_y}")

# --- Exposure and frame rate ---
camera.ExposureAuto.SetValue("Off")
camera.ExposureTime.SetValue(exposure_time_us)

try:
    camera.AcquisitionFrameRateEnable.SetValue(True)
    camera.AcquisitionFrameRate.SetValue(target_fps)
    print(f"[INFO] Frame rate set to {camera.AcquisitionFrameRate.GetValue():.2f} FPS")
except Exception as e:
    print(f"[WARNING] Could not set frame rate: {e}")

# --- Configure trigger output ---
camera.LineSelector.SetValue("Line3")
camera.LineMode.SetValue("Output")
camera.LineSource.SetValue("ExposureActive")

# --- Image converter ---
converter = pylon.ImageFormatConverter()
converter.OutputPixelFormat = pylon.PixelType_Mono16 if "12" in pixel_format else pylon.PixelType_Mono8
converter.OutputBitAlignment = pylon.OutputBitAlignment_MsbAligned

print(f"[INFO] Capturing {num_images} still images...")
print(f"[INFO] Saving as TIFF in: {os.path.abspath(save_folder)}")

# --- Acquisition ---
camera.StartGrabbingMax(num_images, pylon.GrabStrategy_OneByOne)
frame_counter = 0
start_time = time.time()

while camera.IsGrabbing():
    grabResult = camera.RetrieveResult(5000, pylon.TimeoutHandling_ThrowException)
    if grabResult.GrabSucceeded():
        image = converter.Convert(grabResult)
        img = image.GetArray()

        # --- Save image as .tiff ---
        filename = os.path.join(save_folder, f"{base_filename}_{frame_counter:04d}.tiff")
        cv2.imwrite(filename, img)
        #print(f"[INFO] Saved {filename}")
        frame_counter += 1
    grabResult.Release()

camera.StopGrabbing()
camera.Close()

elapsed = time.time() - start_time
print(f"[INFO] Capture complete: {frame_counter} images saved in {elapsed:.2f} seconds.")
print(f"[INFO] Folder created: {save_folder}")
