from pypylon import pylon
import cv2
import time
import os

# === USER PARAMETERS ===
base_filename = "output_video.avi"   # Base filename
fps = 100                            # Frames per second
duration_seconds = 10000                 # Recording duration (seconds)
exposure_time_us = 2000              # Exposure time in microseconds
# ========================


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


# Generate a unique filename
output_filename = get_unique_filename(base_filename)

# === CAMERA INITIALIZATION ===
camera = pylon.InstantCamera(pylon.TlFactory.GetInstance().CreateFirstDevice())
camera.Open()

# --- Configure exposure ---
camera.ExposureAuto.SetValue("Off")
camera.ExposureTime.SetValue(exposure_time_us)

# --- Configure Line3 as output for ExposureActive ---
camera.LineSelector.SetValue("Line3")       # Select physical line 3
camera.LineMode.SetValue("Output")          # Configure as output
camera.LineSource.SetValue("ExposureActive")# Line3 goes HIGH during exposure

print("[INFO] Line3 configured as ExposureActive output")

# --- Setup for image grabbing ---
camera.StartGrabbing(pylon.GrabStrategy_LatestImageOnly)

converter = pylon.ImageFormatConverter()
converter.OutputPixelFormat = pylon.PixelType_BGR8packed
converter.OutputBitAlignment = pylon.OutputBitAlignment_MsbAligned

# --- Prepare video writer ---
width = camera.Width.GetValue()
height = camera.Height.GetValue()
video_writer = cv2.VideoWriter(
    output_filename,
    cv2.VideoWriter_fourcc(*'XVID'),
    fps,
    (width, height)
)

print(f"[INFO] Recording video: {output_filename}")
print(f"[INFO] Duration: {duration_seconds}s  |  FPS: {fps}  |  Exposure: {exposure_time_us} µs")

start_time = time.time()
frame_count = 0

# --- Recording loop ---
while (time.time() - start_time) < duration_seconds and camera.IsGrabbing():
    grabResult = camera.RetrieveResult(5000, pylon.TimeoutHandling_ThrowException)
    if grabResult.GrabSucceeded():
        image = converter.Convert(grabResult)
        img = image.GetArray()
        video_writer.write(img)
        frame_count += 1
    grabResult.Release()

# --- Cleanup ---
camera.StopGrabbing()
camera.Close()
video_writer.release()

print(f"[INFO] Video saved: {output_filename}")
print(f"[INFO] Total frames captured: {frame_count}")
