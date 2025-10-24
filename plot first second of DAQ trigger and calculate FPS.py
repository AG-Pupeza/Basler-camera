# -*- coding: utf-8 -*-
"""
Created on Wed Oct 15 18:23:07 2025

@author: SomethingWithLasers
"""

import numpy as np
import matplotlib.pyplot as plt
from scipy.signal import find_peaks

data_path = "E:\\lakshya codes\\DAQ trial\\Trigger data_10000_96 sec_2.dat"

%matplotlib qt

# import h5py

def read_data(path, nchannels=2, subsampling=1, plot=False, memmap=True, dtype='<i2'): # from Yuan, adapted to use memmap
    if memmap:
      content = np.memmap(path, dtype=dtype)
    else:
      f = open(path,'r')
      content = np.fromfile(f, dtype=dtype)
      f.close()
    
    content_dict = {}
    for i in range(nchannels):
        content_dict['channel_'+str(i+1)] = content[i::nchannels*subsampling]
        if plot:
            plt.plot(content_dict['channel_'+str(i+1)])
            plt.title('channel_'+str(i+1))
            plt.xlabel('measurement point')
            plt.xlabel('Voltage [mV]')
            plt.show()
    
    return content_dict


data=read_data(data_path,nchannels=1)
signal = data["channel_1"]   #one second data assuming 10MHz sampling rate


signal = signal - np.mean(signal)
signal = abs(signal)
peaks = find_peaks(signal,height = 150,distance = 2500)[0]
print(len(peaks),"FPS detected")

plt.plot(abs(signal))
plt.scatter(peaks,abs(signal[peaks]),color='r')

