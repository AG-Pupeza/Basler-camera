from pypylon import pylon
import cv2
import time
import os
import configparser
import subprocess
import time
import pyautogui
from datetime import datetime
pyautogui.FAILSAFE = False



# == SET WORKING DIRECTORY ==
os.chdir("E:\\lakshya codes\\DAQ trial")

# === USER PARAMETERS ===
num_images = 2000                   # Number of still images to capture
exposure_time_us = 60                # Exposure time (µs)
target_fps = 1040                     # Desired frame rate (Hz)
base_folder = "captured_frames"       # Root folder for all captures
base_filename = "frame"               # Base name for image files
base_filename_data = "data with images.dat"       # Base filename for data file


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


# --- Image format & ROI settings ---
pixel_format = "Mono8"             # "Mono8", "Mono12", etc.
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

# max_fps = camera.AcquisitionFrameRate.Max
# camera.AcquisitionFrameRate.SetValue(max_fps)
# print(f"[INFO] Fast acquisition: FPS set to {max_fps:.2f}")



print(f"[INFO] ROI set: width={image_width}, height={image_height}, "
      f"offsetX={offset_x}, offsetY={offset_y}")

# --- Exposure and frame rate ---
camera.ExposureAuto.SetValue("Off")
camera.ExposureTime.SetValue(exposure_time_us)
camera.ExposureMode.SetValue("Timed")
camera.TriggerMode.SetValue("Off")

# >>> Set desired frame rate <<<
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
converter.OutputPixelFormat = pylon.PixelType_BGR8packed
converter.OutputBitAlignment = pylon.OutputBitAlignment_MsbAligned

# --- Fast image aquisition ---

camera.AcquisitionMode.SetValue("Continuous")

# Increase buffer count
camera.MaxNumBuffer = 50

# Use faster grab strategy
camera.StartGrabbing(pylon.GrabStrategy_LatestImageOnly)



print(f"[INFO] Capturing {num_images} still images...")
print(f"[INFO] Saving to: {os.path.abspath(save_folder)}")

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

# --- Acquisition ---
camera.StartGrabbingMax(num_images, pylon.GrabStrategy_LatestImageOnly)  # Grab max num_images images
frame_counter = 0
start_time = time.time()



try:
    process = subprocess.Popen([exe_path])    # Start the .exe file (non-blocking) (start data recording)
    # time.sleep(1)                           # Short delay to ensure .exe starts
    start_time = time.time()                  # Start time for duration tracking
        # --- Camera recording loop ---
    while camera.IsGrabbing():
        grabResult = camera.RetrieveResult(5000, pylon.TimeoutHandling_Return)
        if grabResult and grabResult.GrabSucceeded():
            image = converter.Convert(grabResult)
            img = image.GetArray()
            filename = os.path.join(save_folder, f"{base_filename}_{frame_counter:04d}.png")
            cv2.imwrite(filename, img)
            # print(f"[INFO] Saved {filename}")
            # print("Resulting FPS:", camera.ResultingFrameRate.GetValue())
            frame_counter += 1
        grabResult.Release()                  #Camera recording stop

    elapsed = time.time() - start_time
    print(f"[INFO] Capture complete: {frame_counter} images saved in {elapsed:.2f} seconds.")
    print(f"[INFO] Actual FPS: {frame_counter / elapsed:.2f}")

    time.sleep(1)
    # Press ESC key
    pyautogui.press('esc')
    print("Waited for 1 second.")
    process.terminate()                  # Wait for 5 seconds to ensure .exe stops
    time.sleep

except FileNotFoundError:
    print("The specified .exe file was not found.")
except Exception as e:
    print(f"An error occurred: {e}")


# --- Camera Cleanup ---
camera.StopGrabbing()
camera.Close()

time.sleep(2)
# --- Rename the data file ---
oldname = "output_1.dat"
os.rename(oldname,output_filename_data)


print(f"[INFO] Folder created: {save_folder}")
print(f"[INFO] Data saved: {output_filename_data}")

