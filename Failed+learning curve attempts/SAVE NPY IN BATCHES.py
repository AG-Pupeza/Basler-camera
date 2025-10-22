# -*- coding: utf-8 -*-
"""
Created on Wed Oct 22 10:53:17 2025

@author: SomethingWithLasers
"""

import threading, queue, time, os
from datetime import datetime
import cv2
import numpy as np
from pypylon import pylon
import gc
import psutil, os


# ================= USER CONFIG =================
NUM_IMAGES = 210000             # total images to capture
QUEUE_MAXSIZE = 50000           # RAM buffer (frames)
WATCHDOG_INTERVAL = 2.0       # seconds
EXPOSURE_TIME = 60              # Exposure time (µs)
PIXEL_FORMAT = "Mono8"        # or "Mono12", "BayerRG8", etc.
FPS_TARGET = 1040.0           # desired FPS
SAVE_FORMAT = ".npy"         # output file format npy,tiff, png .jpg,raw etc. default is npy
BATCH_SIZE = 500
SAVE_DIR_BASE = "recordings"  # base output directory
SHOW_WARNINGS = True          # print warnings if queue >80%
IMAGE_WIDTH = 320               # ROI width
IMAGE_HEIGHT = 512              # ROI height
OFFSET_X = 0
OFFSET_Y = 0
BATCH_SIZE = 1000
# =================================================

# === Setup output directory ===
timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
SAVE_DIR = os.path.join(SAVE_DIR_BASE, f"session_{timestamp}")
os.makedirs(SAVE_DIR, exist_ok=True)
print(f"[INFO] Saving {NUM_IMAGES} images to: {SAVE_DIR}")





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

# ========== THREAD 1: Saver Thread ==========

t_last_log = time.time()

def saver_thread(frame_queue, stop_event, total_frames):
    
    global t_last_log,batch_index, saved_count
    
    """Saver thread to write frames in batches as .npy files."""
    batch = []
    batch_index = 0
    saved_count = 0
    t_last_log = time.time()

    print(f"[Saver] Batch saving started — batch size: {BATCH_SIZE}")

    while not stop_event.is_set() or not frame_queue.empty():
        try:
            # Get next frame from queue
            idx, frame, frame_id = frame_queue.get(timeout=0.1)
        except queue.Empty:
            continue

        batch.append(frame)
        

        # When batch full, save it
        if len(batch) >= BATCH_SIZE:
            filename = os.path.join(SAVE_DIR, f"batch_{batch_index:05d}.npy")
            np.save(filename, np.array(batch, dtype=np.uint8))  # write as a 3D array
            batch.clear()
            batch_index += 1
            saved_count += BATCH_SIZE



    # Save any remaining frames
    if len(batch) > 0:
        filename = os.path.join(SAVE_DIR, f"batch_{batch_index:05d}.npy")
        np.save(filename, np.array(batch, dtype=np.uint8))
        saved_count += len(batch)
        print(f"[Saver] Final partial batch saved ({len(batch)} frames).")

    frame_queue.task_done()

    print(f"[Saver] Finished saving {saved_count} frames total.")









# def saver_thread():
#    while not stop_event.is_set() or not frame_queue.empty():
#        try:
#            idx, frame, frame_id = frame_queue.get(timeout=0.1)
#        except queue.Empty:
#            continue

#        if SAVE_FORMAT.lower() in [".png", ".tiff", ".tif", ".bmp", ".jpg"]:
#            filename = os.path.join(SAVE_DIR, f"frame_{idx:06d}{SAVE_FORMAT}")
#            cv2.imwrite(filename, frame)
#        elif SAVE_FORMAT.lower() == ".npy":
#            np.save(os.path.join(SAVE_DIR, f"frame_{idx:06d}.npy"), frame)
#        elif SAVE_FORMAT.lower() == ".raw":
#            frame.tofile(f"frame_{idx:06d}")  # Fastest possible raw write  
       
#        else:
#            # Fallback: Save as .npy to ensure data isn’t lost
#            print(f"[WARNING] Unsupported format '{SAVE_FORMAT}'. Saving as .npy instead.")
#            np.save(os.path.join(SAVE_DIR, f"frame_{idx:06d}.npy"), frame)


#        frame_queue.task_done()

# ========== THREAD 2: Watchdog + FPS Monitor ==========
def watchdog_thread():
    global t_last_log , batch_index, saved_count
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
        gc.collect()

        used = frame_queue.qsize()
        perc = 100.0 * used / frame_queue.maxsize
        print(f"[WATCHDOG] Queue: {used}/{frame_queue.maxsize} ({perc:.1f}%) | Live FPS: {live_fps:.1f}")
        if SHOW_WARNINGS and perc > 80:
            print("[WARNING] Queue >80% full – disk may be lagging.")
            
        # periodic log
        
        if time.time() - t_last_log > 2.0:
            print(f"[Saver] Saved {saved_count}/{NUM_IMAGES} frames "
                  f"({batch_index} batches, queue={frame_queue.qsize()})")
            t_last_log = time.time()

# ========== MAIN THREAD: Camera Capture ==========
t_saver = threading.Thread(target=saver_thread,args = (frame_queue,stop_event,NUM_IMAGES), daemon=True)
t_watchdog = threading.Thread(target=watchdog_thread, daemon=True)
t_saver.start()
t_watchdog.start()

camera.StartGrabbing(pylon.GrabStrategy_OneByOne)
print("[INFO] Acquisition started...")

try:
    while camera.IsGrabbing() and frames_captured < NUM_IMAGES:
        grabResult = camera.RetrieveResult(5000, pylon.TimeoutHandling_ThrowException)
        if grabResult.GrabSucceeded():
            frame_id = grabResult.BlockID
            if last_block_id is not None and frame_id != last_block_id + 1:
                print(f"[WARNING] Dropped frame between {last_block_id} and {frame_id}")
            last_block_id = frame_id

            img = converter.Convert(grabResult).GetArray()

            # Put in queue (blocking, ensures no frame lost)
            frame_queue.put((frames_captured, img, frame_id))
            with fps_lock:
                frame_counter += 1
            frames_captured += 1

        grabResult.Release()

except KeyboardInterrupt:
    print("[INFO] Interrupted by user.")

finally:
    stop_event.set()
    camera.StopGrabbing()
    camera.Close()
    frame_queue.join()  # Wait until all frames saved

end_time = time.time()
duration = end_time - start_time
fps_measured = frames_captured / duration if duration > 0 else 0

print("\n========== FINAL REPORT ==========")
print(f"Frames captured: {frames_captured}")
print(f"Total time: {duration:.2f} s")
print(f"Average FPS: {fps_measured:.2f}")
print(f"Saved to: {SAVE_DIR}")
print("===================================")
