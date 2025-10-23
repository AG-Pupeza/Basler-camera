import threading, queue, time, os
from datetime import datetime
import cv2
import numpy as np
from pypylon import pylon
import configparser
import subprocess
import pyautogui

pyautogui.FAILSAFE = False

# == SET WORKING DIRECTORY (directory should have Stream2Disk.exe) == 
# == also data from DAQ will be saved here ==
FILEPATH = "E:\\lakshya codes\\DAQ trial"
os.chdir(FILEPATH)


# ================= USER CONFIG =================
NUM_IMAGES = 10000              # total images to capture
QUEUE_MAXSIZE = 10000           # RAM buffer (frames)
WATCHDOG_INTERVAL = 2.0         # seconds
PIXEL_FORMAT = "Mono8"          # or "Mono12", "BayerRG8", etc.
EXPOSURE_TIME = 60              # Exposure time (µs)
FPS_TARGET = 1040.0             # desired FPS
IMAGE_WIDTH = 320               # ROI width
IMAGE_HEIGHT = 512              # ROI height
OFFSET_X = 0
OFFSET_Y = 0
SAVE_FORMAT = ".npy"            # output file format
SAVE_DIR_BASE = "IMAGES"        # base output directory
FOLDER_NAME = "CAPTURE"
FILE_NAME = "frame"
SHOW_WARNINGS = True            # print warnings if queue >80%
BASE_FILENAME_DATA = "data 2sec delay.dat"       # Base filename for data file
# =================================================
#GET UNIQUE FILENAME FOR DATA FILE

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
OUTPUT_FILENAME_DATA= get_unique_filename(BASE_FILENAME_DATA)

# === Setup output directory ===
timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
save_dir = os.path.join(SAVE_DIR_BASE, f"{FOLDER_NAME}_{timestamp}")
os.makedirs(save_dir, exist_ok=True)
print(f"[INFO] Saving {NUM_IMAGES} images to: {save_dir}")

# === Initialize camera ===
camera = pylon.InstantCamera(pylon.TlFactory.GetInstance().CreateFirstDevice())
camera.Open()

# --- Camera-side configuration (for zero frame loss) ---
camera.AcquisitionMode.SetValue("Continuous")
camera.TriggerMode.SetValue("Off")                        # Free-run
camera.ExposureAuto.SetValue("Off")                       # Stable exposure timing
camera.PixelFormat.SetValue(PIXEL_FORMAT)
camera.SensorReadoutMode.SetValue("Fast")

try: camera.StreamBufferHandlingMode.SetValue("OldestFirst")
except: pass
camera.DeviceLinkThroughputLimitMode.SetValue("Off")      # Max throughput

try:
    camera.AcquisitionFrameRateEnable.SetValue(True)
    camera.AcquisitionFrameRate.SetValue(FPS_TARGET)
except Exception:
    pass

# === Exposure & acquisition setup ===
camera.ExposureAuto.SetValue("Off")
camera.ExposureTime.SetValue(EXPOSURE_TIME)

# Ensure ROI fits within limits
max_w, max_h = camera.Width.Max, camera.Height.Max
image_width = min(IMAGE_WIDTH, max_w)
image_height = min(IMAGE_HEIGHT, max_h)
camera.Width.SetValue(image_width)
camera.Height.SetValue(image_height)
camera.OffsetX.SetValue(OFFSET_X)
camera.OffsetY.SetValue(OFFSET_Y)
print(f"[INFO] ROI: {image_width}x{image_height}")


# === Configure trigger output (Line3 = ExposureActive) (DATA SAVED BY DAQ CARD) ===
try:
    camera.LineSelector.SetValue("Line3")
    camera.LineMode.SetValue("Output")
    camera.LineSource.SetValue("ExposureActive")
    print("[INFO] Line3 configured as ExposureActive output.")
except Exception:
    print("[WARNING] Could not configure Line3 trigger output.")



camera.MaxNumBuffer = 99999
# camera.GevStreamChannelSelector.SetValue("StreamChannel0")
# camera.GevStreamChannelMode.SetValue("Auto")


# === Image converter ===
converter = pylon.ImageFormatConverter()
if "12" in PIXEL_FORMAT or "10" in PIXEL_FORMAT:
    converter.OutputPixelFormat = pylon.PixelType_Mono16
else:
    converter.OutputPixelFormat = pylon.PixelType_Mono8
converter.OutputBitAlignment = pylon.OutputBitAlignment_MsbAligned

# === Thread communication ===
frame_queue = queue.Queue(maxsize=QUEUE_MAXSIZE)
stop_event = threading.Event()
frame_counter = 0
fps_lock = threading.Lock()
last_block_id = None
start_time = time.time()
frames_captured = 0
dropped_frames = 0

# ========== THREAD 1: Saver Thread ==========
# def saver_thread():
#     while not stop_event.is_set() or not frame_queue.empty():
#         try:
#             idx, frame, frame_id = frame_queue.get(timeout=0.1)
#         except queue.Empty:
#             continue
#         filename = os.path.join(save_dir, f"{FILE_NAME}_{idx:06d}{SAVE_FORMAT}")
#         cv2.imwrite(filename, frame)
#         frame_queue.task_done()

def saver_thread():
    while not stop_event.is_set() or not frame_queue.empty():
        try:
            idx, frame, frame_id = frame_queue.get(timeout=0.1)
        except queue.Empty:
            continue

        if SAVE_FORMAT.lower() in [".png", ".tiff", ".tif", ".bmp", ".jpg"]:
            filename = os.path.join(save_dir, f"frame_{idx:06d}{SAVE_FORMAT}")
            cv2.imwrite(filename, frame)
        elif SAVE_FORMAT.lower() == ".npy":
            np.save(os.path.join(save_dir, f"frame_{idx:06d}.npy"), frame)
        elif SAVE_FORMAT.lower() == ".raw":
            frame.tofile(f"frame_{idx:06d}")  # Fastest possible raw write    
        else:
            # Fallback: Save as .npy to ensure data isn’t lost
            print(f"[WARNING] Unsupported format '{SAVE_FORMAT}'. Saving as .npy instead.")
            np.save(os.path.join(save_dir, f"frame_{idx:06d}.npy"), frame)
            
        frame_queue.task_done()


# ========== THREAD 2: Watchdog + FPS Monitor ==========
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
        print(f"[WATCHDOG] Progress: {current_count} / {NUM_IMAGES} Queue: {used}/{frame_queue.maxsize} ({perc:.1f}%) | Live FPS: {live_fps:.1f}",end="\r",flush=True)
        if SHOW_WARNINGS and perc > 80:
            print("[WARNING] Queue >80% full – disk may be lagging.")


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


# ========== MAIN THREAD: Camera Capture ==========
t_saver = threading.Thread(target=saver_thread, daemon=True)
t_watchdog = threading.Thread(target=watchdog_thread, daemon=True)
t_saver.start()
t_watchdog.start()

# camera.StartGrabbing(pylon.GrabStrategy_OneByOne)
print("[INFO] Acquisition started...")

try:
    process = subprocess.Popen([exe_path])    # Start the .exe file (non-blocking) (start data recording)
    time.sleep(3)                           # Short delay to ensure .exe starts befor grabbing
    start_time = time.time()                  # Start time for duration tracking
    camera.StartGrabbing(pylon.GrabStrategy_OneByOne)

    # ===== CAMERA RECORDING LOOP =====
    # Important: copy image data out of SDK buffer before releasing the grabResult
    # and avoid blocking indefinitely when the queue is full. If the queue is full
    # we drop the frame to avoid growing memory usage.
    while camera.IsGrabbing() and frames_captured < NUM_IMAGES:
        grabResult = camera.RetrieveResult(5000, pylon.TimeoutHandling_ThrowException)
        try:
            if grabResult.GrabSucceeded():
                frame_id = grabResult.BlockID
                if last_block_id is not None and frame_id != last_block_id + 1:
                    print(f"[WARNING] Dropped frame between {last_block_id} and {frame_id}")
                last_block_id = frame_id

                # Convert and copy image data immediately to detach from SDK buffer
                img = converter.Convert(grabResult).GetArray().copy()

                # Try to enqueue with short timeout. If the queue is full we drop the frame
                # and increment dropped_frames to avoid unbounded memory growth.
                try:
                    frame_queue.put((frames_captured, img, frame_id), timeout=0.2)
                    with fps_lock:
                        frame_counter += 1
                    frames_captured += 1
                except queue.Full:
                    dropped_frames += 1
                    if SHOW_WARNINGS:
                        print(f"[WARNING] Frame queue full. Dropping frame {frame_id}. Dropped so far: {dropped_frames}")
        finally:
            # Always release the grabResult to return SDK-managed buffers
            try:
                grabResult.Release()
            except Exception:
                pass
    
    camera.StopGrabbing()
    time.sleep(1)
    # Press ESC key
    pyautogui.press('esc')
    print("Waited for 1 second.")
    process.terminate()                  # Wait for 1 seconds to ensure .exe stops

except KeyboardInterrupt:
    print("[INFO] Interrupted by user.")
    time.sleep(1)
    # Press ESC key
    pyautogui.press('esc')
    time.sleep(2)
    pyautogui.press('esc')
    print("Waited for 1 second before stopping ADC.")
    process.terminate()                  # Wait for 5 seconds to ensure .exe stops

except FileNotFoundError:
    print("The specified .exe file was not found.")
except Exception as e:
    print(f"An error occurred: {e}")

finally:
    stop_event.set()
    grabResult.Release()
    camera.Close()
    frame_queue.join()  # Wait until all frames saved

end_time = time.time()
duration = end_time - start_time
fps_measured = frames_captured / duration if duration > 0 else 0

# --- Rename the data file ---
os.chdir(FILEPATH)
oldname = "output_1.dat"
os.rename(oldname,OUTPUT_FILENAME_DATA)


print("\n========== FINAL REPORT ==========")
print(f"[INFO] Data file saved as: {OUTPUT_FILENAME_DATA}")
print(f"Frames captured: {frames_captured}")
print(f"Total time: {duration:.2f} s")
print(f"Average FPS: {fps_measured:.2f}")
print(f"Saved to: {save_dir}")
print("===================================")
