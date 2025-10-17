from pypylon import pylon
import cv2
import time
import os
import configparser
import subprocess
import time
import pyautogui
from datetime import datetime


# == SET WORKING DIRECTORY ==
os.chdir("E:\\lakshya codes")

# === USER PARAMETERS ===
base_filename_video = "Video trial.avi"   # Base filename for video file
fps = 100                                # Frames per second
duration_seconds = 5                       # Recording duration (seconds)
exposure_time_us = 2000                    # Exposure time in microseconds
base_filename_data = "data with video.dat"       # Base filename for data file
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


# Generate a unique filename for video and data file 
output_filename_video = get_unique_filename(base_filename_video)
output_filename_data = get_unique_filename(base_filename_data)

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
    output_filename_video,
    cv2.VideoWriter_fourcc(*'XVID'),
    fps,
    (width, height)
)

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


print(f"[INFO] Recording video: {output_filename_video}")
print(f"[INFO] Recording data: {output_filename_data}")
print(f"[INFO] Duration: {duration_seconds}s  |  FPS: {fps}  |  Exposure: {exposure_time_us} µs")


frame_count = 0

try:
    process = subprocess.Popen([exe_path])    # Start the .exe file (non-blocking) (start data recording)
    time.sleep(0.1)                           # Short delay to ensure .exe starts
    start_time = time.time()                  # Start time for duration tracking
        # --- Camera recording loop ---
    while (time.time() - start_time) < duration_seconds and camera.IsGrabbing():
        
        grabResult = camera.RetrieveResult(5000, pylon.TimeoutHandling_ThrowException)
        if grabResult.GrabSucceeded():
            image = converter.Convert(grabResult)
            img = image.GetArray()
            video_writer.write(img)
            frame_count += 1
        grabResult.Release()                   #Camera recording stop

    # Now stop data recording
    # Press ESC key
    pyautogui.press('esc')
    print("Data saving stopped.")
    process.terminate()
    time.sleep(2)                   # Wait for 2 seconds to ensure .exe stops



except FileNotFoundError:
    print("The specified .exe file was not found.")
except Exception as e:
    print(f"An error occurred: {e}")

# --- Camera Cleanup ---
camera.StopGrabbing()
camera.Close()
video_writer.release()
# --- Rename the data file ---
oldname = "output_1.dat"
os.rename(oldname,output_filename_data)

print(f"[INFO] Video saved: {output_filename_video}")
print(f"[INFO] Data saved: {output_filename_data}")
print(f"[INFO] Total frames captured: {frame_count}")
