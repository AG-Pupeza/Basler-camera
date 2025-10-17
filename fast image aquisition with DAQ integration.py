import os
import cv2
import time
import threading
from queue import Queue
from datetime import datetime
from pypylon import pylon
import configparser
import subprocess
import pyautogui

pyautogui.FAILSAFE = False

# == SET WORKING DIRECTORY (directory should have Stream2Disk.exe) == 
# == also data from DAQ will be saved here ==
os.chdir("E:\\lakshya codes\\DAQ trial")

# ------------------- USER SETTINGS -------------------
num_images = 5000               # Number of images to capture
exposure_time_us = 100         # Exposure time (µs)
target_fps = 1100               # Desired FPS
pixel_format = "Mono8"          # Mono8, Mono12, Mono12p, etc.
image_width = 320              # ROI width
image_height = 512              # ROI height
offset_x = 0
offset_y = 0
base_folder = "captures"        # Root folder
base_filename = "frame"         # File name prefix
save_as_tiff = True             # Save images as .tiff
use_compression = True         # LZW compression (lossless)
queue_size = 10000               # Frame queue depth for writer thread

base_filename_data = "data with images.dat"       # Base filename for data file

# ------------------------------------------------------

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
output_filename_data = get_unique_filename(base_filename_data)


# === Create timestamped folder for images ===
timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
save_dir = os.path.join(base_folder, f"capture_{timestamp}")
os.makedirs(save_dir, exist_ok=True)

# === Initialize camera ===
camera = pylon.InstantCamera(pylon.TlFactory.GetInstance().CreateFirstDevice())
camera.Open()
print(f"[INFO] Using camera: {camera.GetDeviceInfo().GetModelName()}")

# === Configure image format and ROI ===
try:
    camera.PixelFormat.SetValue(pixel_format)
    print(f"[INFO] Pixel format set to: {pixel_format}")
except Exception as e:
    print(f"[WARNING] Could not set pixel format: {e}")

# Ensure ROI fits within limits
max_w, max_h = camera.Width.Max, camera.Height.Max
image_width = min(image_width, max_w)
image_height = min(image_height, max_h)
camera.Width.SetValue(image_width)
camera.Height.SetValue(image_height)
camera.OffsetX.SetValue(offset_x)
camera.OffsetY.SetValue(offset_y)
print(f"[INFO] ROI: {image_width}x{image_height}")

# === Exposure & acquisition setup ===
camera.ExposureAuto.SetValue("Off")
camera.ExposureTime.SetValue(exposure_time_us)

camera.AcquisitionMode.SetValue("Continuous")
camera.TriggerMode.SetValue("Off")

try:
    camera.AcquisitionFrameRateEnable.SetValue(True)
    camera.AcquisitionFrameRate.SetValue(target_fps)
except Exception as e:
    print(f"[WARNING] Could not set frame rate: {e}")

# Disable bandwidth throttling if possible
try:
    camera.DeviceLinkThroughputLimitMode.SetValue("Off")
except Exception:
    pass

# === Fast acquisition mode confirmation ===
print(f"[INFO] Fast acquisition enabled:")
print(f"       Exposure = {camera.ExposureTime.GetValue()} µs")
print(f"       FrameRate = {camera.ResultingFrameRate.GetValue():.2f} FPS")

# === Configure trigger output (Line3 = ExposureActive) ===
try:
    camera.LineSelector.SetValue("Line3")
    camera.LineMode.SetValue("Output")
    camera.LineSource.SetValue("ExposureActive")
    print("[INFO] Line3 configured as ExposureActive output.")
except Exception:
    print("[WARNING] Could not configure Line3 trigger output.")

# === Image converter ===
converter = pylon.ImageFormatConverter()
if "12" in pixel_format or "10" in pixel_format:
    converter.OutputPixelFormat = pylon.PixelType_Mono16
else:
    converter.OutputPixelFormat = pylon.PixelType_Mono8
converter.OutputBitAlignment = pylon.OutputBitAlignment_MsbAligned

# === Thread-safe frame queue ===
frame_queue = Queue(maxsize=queue_size)
stop_flag = threading.Event()

# === Writer thread function ===
def writer_thread():
    while not stop_flag.is_set() or not frame_queue.empty():
        try:
            filename, img = frame_queue.get(timeout=0.2)
        except:
            continue
        if img is None:
            continue
        params = [cv2.IMWRITE_TIFF_COMPRESSION, 1] if use_compression else []
        cv2.imwrite(filename, img, params)
        frame_queue.task_done()

writer = threading.Thread(target=writer_thread, daemon=True)
writer.start()

# === SETUP DAQ parammeters for aquisition ===

Stream2Disk = configparser.ConfigParser()

# --- ADC CONFIGURATION ---
ini_text = """[Acquisition]
Mode = Single
SampleRate = 10000000
Depth = -1
SegmentSize = -1
SegmentCount = 1
TriggerHoldOff = 0
TriggerDelay = 0
TriggerTimeOut = 0
ExtClk = 0

[Channel1]
Range = 10000
Coupling = DC
Impedance = 50

[Channel2]
Range = 10000
Coupling = DC
Impedance = 50

[Channel3]
Range = 10000
Coupling = DC
Impedance = 50

[Channel4]
Range = 10000
Coupling =DC
Impedance = 50

[Trigger1]
Condition = Rising
Level = 0
Source = 0

[StmConfig]
; Save streaming data into a file 
; 1=Save, 0=Discard
SaveToFile = 1
; WINDOWS file flag
; Depending on the CPU chipset, the speed of saving to disk can be optimized with this flag
FileFlagNoBuffering = 0
; Behavior of the program when the FIFO overflow error is detected
; =1: Stop the program rigth away
; =0: Transfer all valid data remain in memory then stop
ErrorHandlingMode = 1
;Timeout data transfer in milliseconds
TimeoutOnTransfer = 500000
;Stream Buffer Size in bytes
BufferSize = 8388608
; The name of the file to save data. The extension .dat will be added to the file name
DataFile = output
;Data Packing mode - Only available on CompuScope EON Expresss
; 0 = Unpack, 1 = Packed_8, 2 = Packed_12
DataPackMode = 0"""

with open('Stream2Disk.ini', 'w') as f:
    f.write(ini_text)

    
exe_name = "GageStream2Disk.exe"     
exe_path = os.path.join(os.getcwd(), exe_name)



# === Start high-speed image acquisition ===
camera.MaxNumBuffer = 100
camera.StartGrabbing(pylon.GrabStrategy_LatestImageOnly)
print(f"[INFO] Starting high-speed acquisition for {num_images} frames...")

start_time = time.time()
frame_count = 0
start_time = time.time()
last_display = start_time
fps_window_count = 0


try:
    process = subprocess.Popen([exe_path])    # Start the .exe file (non-blocking) (start data recording)
    # time.sleep(1)                           # Short delay to ensure .exe starts
    start_time = time.time()                  # Start time for duration tracking
        # --- Camera recording loop ---
    while camera.IsGrabbing() and frame_count < num_images:
        grabResult = camera.RetrieveResult(5000, pylon.TimeoutHandling_ThrowException)
        if grabResult.GrabSucceeded():
            img = converter.Convert(grabResult).GetArray()
            grabResult.Release()

            filename = os.path.join(
                save_dir,
                f"{base_filename}_{frame_count:04d}.tiff" if save_as_tiff else f"{base_filename}_{frame_count:04d}.png"
            )

            # Block until space is available (no frame drops)
            frame_queue.put((filename, img))

            frame_count += 1
            fps_window_count += 1

            now = time.time()
            if now - last_display >= fps_display_interval:
                fps = fps_window_count / (now - last_display)
                total_fps = frame_count / (now - start_time)
                print(f"[LIVE] Captured: {frame_count}/{num_images} | Instant FPS: {fps:.1f} | Avg FPS: {total_fps:.1f}")
                fps_window_count = 0
                last_display = now

    
    time.sleep(1)
    # Press ESC key
    pyautogui.press('esc')
    print(f"Waited for 1 second.")
    process.terminate()                  # Wait for 5 seconds to ensure .exe stops

except FileNotFoundError:
    print("The specified .exe file was not found.")
except Exception as e:
    print(f"An error occurred: {e}")


# --- Camera Cleanup ---
camera.StopGrabbing()
camera.Close()

# === Wait for writer thread to finish ===
frame_queue.join()
stop_flag.set()
writer.join(timeout=2)

elapsed = time.time() - start_time
print(f"[INFO] Capture complete: {frame_count} images in {elapsed:.3f} s ({count/elapsed:.1f} FPS)")
print(f"[INFO] Images saved in: {save_dir}")


time.sleep(2)
# --- Rename the data file ---
oldname = "output_1.dat"
os.rename(oldname,output_filename_data)


# print(f"[INFO] Folder created: {save_folder}")
print(f"[INFO] Data saved: {output_filename_data}")

