#!/usr/bin/env python
"""Test FFmpeg window capture."""
import subprocess
import os
import time

project_dir = r"C:\Users\nkema\OneDrive\Desktop\kestrel autonomics"

# Try capturing a specific window instead of full desktop
# First, let's try with index=0 (default monitor)
cmd = [
    "ffmpeg",
    "-f", "gdigrab",
    "-framerate", "15",
    "-i", "desktop",
    "-t", "10",
    "-c:v", "libx264",
    "-pix_fmt", "yuv420p",
    os.path.join(project_dir, "test_window.mp4")
]

proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
time.sleep(5)
proc.terminate()
try:
    proc.wait(timeout=5)
except:
    proc.kill()

video_path = os.path.join(project_dir, "test_window.mp4")
if os.path.exists(video_path):
    size = os.path.getsize(video_path)
    print(f"Video created: {size} bytes")
    # Get duration
    result = subprocess.run(
        ["ffmpeg", "-i", video_path, "2>&1"],
        capture_output=True, text=True, cwd=project_dir
    )
    for line in result.stderr.split("\n"):
        if "Duration" in line:
            print(f"Duration: {line.strip()}")
            break
else:
    print("Video NOT created")