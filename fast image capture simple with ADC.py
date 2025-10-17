import os
import cv2
import time
from datetime import datetime
from pypylon import pylon
import threading
import configparser
import subprocess
import pyautogui
import queue

pyautogui.FAILSAFE = True

# == SET WORKING DIRECTORY (directory should have Stream2Disk.exe) == 
# == also data from DAQ will be saved here ==
os.chdir("E:\\lakshya codes\\DAQ trial")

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

# for data file 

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

try: camera.StreamBufferHandlingMode.SetValue("OldestFirst")  #"OldestFirst"
except: pass
camera.AcquisitionFrameRateEnable.SetValue(True)
camera.AcquisitionFrameRate.SetValue(target_fps)


try:
    camera.DeviceLinkThroughputLimitMode.SetValue("Off")
except Exception:
    pass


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
converter.OutputPixelFormat = (
    pylon.PixelType_Mono16 if "12" in pixel_format or "10" in pixel_format else pylon.PixelType_Mono8
)
converter.OutputBitAlignment = pylon.OutputBitAlignment_MsbAligned


# # === Shared variables for monitor ===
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
        




# === SETUP DAQ parameters for aquisition ===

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
print("EXE loaded, path joined")

# === Start acquisition ===
camera.MaxNumBuffer = 999999 



frame_count = 0
params = [cv2.IMWRITE_TIFF_COMPRESSION, 1] if use_compression else []


# Start FPS monitor (separate thread)
monitor_thread = threading.Thread(target=fps_monitor, daemon=True)
monitor_thread.start()


# queue + writer thread
q = queue.Queue(maxsize=100000)
stop = object()

def writer():
    idx = 0
    params = [cv2.IMWRITE_TIFF_COMPRESSION, 1]  # 1 = no compression
    while True:
        item = q.get()
        if item is stop: break
        img = item
        path = os.path.join(save_dir, f"{base_filename}_{idx:06d}.tif")
        cv2.imwrite(path, img, params)
        idx += 1
        q.task_done()
        
        
t = threading.Thread(target=writer, daemon=True)
t.start()

print(f"[INFO] Starting acquisition for {num_images} frames...")
start_time = time.time()

try:
    process = subprocess.Popen([exe_path])    # Start the .exe file (non-blocking) (start data recording)
    time.sleep(1)                           # Short delay to ensure .exe starts
    start_time = time.time()                  # Start time for duration tracking
        # --- Camera recording loop ---
    camera.StartGrabbing(pylon.GrabStrategy_OneByOne)  #OnebyOne
    while camera.IsGrabbing() and frame_count < num_images:
        grabResult = camera.RetrieveResult(5000, pylon.TimeoutHandling_ThrowException)
        if grabResult.GrabSucceeded():
            q.put(grabResult.Array)
            grabResult.Release()

            # filename = os.path.join(
            #     save_dir,
            #     f"{base_filename}_{frame_count:04d}.tiff" if save_as_tiff else f"{base_filename}_{frame_count:04d}.png"
            # )
            # cv2.imwrite(filename, img, params)
            frame_count += 1
            frame_counter[0] += 1
            # print("[LIVE] FPS reported by camera = ",camera.ResultingFrameRateAbs.GetValue())

    
    time.sleep(1)
    # Press ESC key
    pyautogui.press('esc')
    print("Waited for 1 second.")
    process.terminate()                  # Wait for 5 seconds to ensure .exe stops

except FileNotFoundError:
    print("The specified .exe file was not found.")
except Exception as e:
    print(f"An error occurred: {e}")

print("measurement loop exited")


camera.StopGrabbing()


hw_fps = 0.0
try:
    hw_fps = camera.ResultingFrameRate.GetValue()
except Exception:
    pass

camera.Close()
del camera


# drain
stop_flag.set()
monitor_thread.join(timeout=1)
q.put(stop)
t.join()


# Clear any leftover frames and force garbage collection
try:
    q.queue.clear()   # Remove any remaining references to frames
except Exception as e:
    print("[WARN] Could not clear queue:", e)

del q, t             # Remove queue and thread objects
import gc
gc.collect()         # Force Python to free memory

elapsed = time.time() - start_time


print("\n[INFO] Capture complete.")
print(f"       Frames captured: {frame_count}")
print(f"       Duration: {elapsed:.3f} s")
print(f"       Average FPS (measured): {frame_count / elapsed:.1f}")
# if hw_fps > 0:
#     print(f"       Reported by camera: {hw_fps:.2f} fps")
print(f"    Images saved to: {save_dir}")


time.sleep(2)
# --- Rename the data file ---
oldname = "output_1.dat"
os.rename(oldname,output_filename_data)


# print(f"[INFO] Folder created: {save_folder}")
print(f"[INFO] Data saved as: {output_filename_data}")



