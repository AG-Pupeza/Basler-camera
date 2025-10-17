# -*- coding: utf-8 -*-
"""
Created on Thu Oct 16 12:53:46 2025

@author: maintenance
"""
#captures means saves
#captures 1040 frames in 1 s at 1040 fps
#captures 10383 frames in 10 s at 1040 fps
#captures 30920 frames in 30 s at 1040 fps
#captures 30710 frames in 50 s at 1040 fps at 64 - time took to record= 54s
#captures 28826 frames in 50 s at 1040 fps at 99999 maxnumbuffer, time took to record= 67s
#captures 51284 frames in 50s at 1040 fps at 99999 maxnumbuffer, time took to record= 77s, max queue size= 100000
#captures 64256 frames in 90s s at 1040 fps at 99999 maxnumbuffer, time took to record= 232s, max queue size= 100000
#captures 64256 frames in 50s s at 1040 fps at 99999 maxnumbuffer, time took to record= 232s, max queue size= 100000, added a for loop for thread.thread (idk what it does tho)??


from pypylon import pylon
import cv2, os, time, threading, queue
from datetime import datetime

record_duration_s = 5
target_fps = 1040
pixel_format = "Mono8"
image_width, image_height = 320, 512
base_folder = "captured_frames"
base_filename = "frame"

# folder
timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
save_folder = os.path.join(base_folder, f"capture_{timestamp}")
os.makedirs(save_folder, exist_ok=True)

# camera
cam = pylon.InstantCamera(pylon.TlFactory.GetInstance().CreateFirstDevice())
cam.Open()
try: cam.SensorReadoutMode.SetValue("Fast")
except: pass
cam.PixelFormat.SetValue(pixel_format)
cam.CenterX.SetValue(False); cam.CenterY.SetValue(False)
cam.OffsetX.SetValue(0); cam.OffsetY.SetValue(0)
cam.Width.SetValue(min(image_width, cam.Width.Max))
cam.Height.SetValue(min(image_height, cam.Height.Max))
cam.TriggerMode.SetValue("Off")
cam.ExposureAuto.SetValue("Off")
cam.AcquisitionFrameRateEnable.SetValue(True)
cam.AcquisitionFrameRate.SetValue(target_fps)

# deeper buffers and ordered retrieval
try: cam.MaxNumBuffer =99999
except: pass
try: cam.StreamBufferHandlingMode.SetValue("OldestFirst")
except: pass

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
        path = os.path.join(save_folder, f"{base_filename}_{idx:06d}.tif")
        cv2.imwrite(path, img, params)
        idx += 1
        q.task_done()

for _ in range(4):
    t = threading.Thread(target=writer, daemon=True); t.start()

# grab
start = time.time()
cam.StartGrabbing(pylon.GrabStrategy_OneByOne)  # do not drop frames
while cam.IsGrabbing():
    grab = cam.RetrieveResult(5000, pylon.TimeoutHandling_ThrowException)
    if grab.GrabSucceeded():
        # Mono8 numpy array, no BGR convert
        q.put(grab.Array)  # same as grab.GetArray()
    grab.Release()
    if time.time() - start >= record_duration_s:
        break

cam.StopGrabbing()
achieved_fps = cam.ResultingFrameRate.GetValue()
cam.Close()
del cam


# drain
q.put(stop); t.join()


# Clear any leftover frames and force garbage collection
try:
    q.queue.clear()   # Remove any remaining references to frames
except Exception as e:
    print("[WARN] Could not clear queue:", e)

del q, t             # Remove queue and thread objects
import gc
gc.collect()         # Force Python to free memory

elapsed = time.time() - start
print(f"[INFO] Actual camera FPS: {achieved_fps:.2f}")
print(f"[INFO] Saved to {save_folder} in {elapsed:.2f}s.")