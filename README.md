# Media Archive Script

## Purpose: 
Group the best resolution .mp4 media files into zip archives, each not exceeding 4.7GB in size

## Behavior:
- Walk through the source directory and its subdirectories to find .mp4 files matching the pattern "res*.mp4"
- For each directory containing such files, select the one with the highest resolution (largest number in the filename)
- Group these selected files into chunks that do not exceed 4.7GB in total size
- Create zip archives for each chunk, naming them sequentially with first and last folder name(e.g., archive_1000-9000.zip)
- Log the process to a file and console, checkpointing progress to allow resuming if interrupted

## Usage:
python archieve.py --source /path/to/source --output /path/to/output

## Requirements:
- Python 3.x
- Standard libraries: argparse, os, sys, zipfile, re, pathlib, logging

## Notes:
- Original media files are not modified or deleted; they are only read and archived