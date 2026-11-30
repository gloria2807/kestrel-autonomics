#!/usr/bin/env python
"""Test short screen recording."""
import subprocess
import os

project_dir = r"C:\Users\nkema\OneDrive\Desktop\kestrel autonomics"
video_path = os.path.join(project_dir, "test_short.mp4")

# Try very short recording
cmd = [
    "ffmpeg",
    "-f", "gdigrab",
    "-framerate", "15",
    "-i", "desktop",
    "-t", "5",  # Just 5 seconds
    "-c:v", "libx264",
    "-pix_fmt", "yuv420p",
    video_path,
]

proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
proc.wait()  # Wait for it to finish
print(f"Process return code: {proc.returncode}")

if os.path.exists(video_path):
    size = os.path.getsize(video_path)
    print(f"File size: {size} bytes")
    # Check if valid
    r = subprocess.run(["ffmpeg", "-i", video_path], capture_output=True, text=True, cwd=project_dir)
    for line in r.stderr.split("\n"):
        if "Duration" in line:
            print(f"Duration: {line.strip()}")
            break
    # Clean up
    os.remove(video_path)
else:
    print("File not created")
    # Get stderr
    print(f"Stderr: {proc.stderr.read()[:300]}")