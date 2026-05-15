"""
Media Archive Script

Purpose: 
	Group the highest resolution .mp4 media files into zip archives, each not exceeding 4.7GB in size

Behavior:
	- Walk through the source directory and its subdirectories to find .mp4 files matching the pattern "res*.mp4"
	- For each directory containing such files, select the one with the highest resolution (largest number in the filename)
	- Group these selected files into chunks that do not exceed 4.7GB in total size
	- Create zip archives for each chunk, naming them sequentially with first and last folder name(e.g., archive_1000-9000.zip)
	- Log the process to a file and console, checkpointing progress to allow resuming if interrupted

Usage:
	python archieve.py --source /path/to/source --output /path/to/output

Requirements:
	- Python 3.x
	- Standard libraries: argparse, os, sys, zipfile, re, pathlib, logging, json

Notes:
	- Original media files are not modified or deleted; they are only read and archived.
"""

from __future__ import annotations
from datetime import datetime
from typing import Iterator		

import argparse
import os
import sys
import zipfile
import re
import logging
import json
from pathlib import Path


SOURCE_ROOT = Path(".")								# default to current directory, can be overridden by --source argument
OUTPUT_DIR = Path("./archives")						# default to "archives" folder inside current directory, can be overridden by --output argument

MAX_ARCHIVE_SIZE = int(1.5 * 1024**3)   			# 1.5GB maximum size for a single archive
ARCHIVE_PREFIX = "archive"
LOG_DIR = Path("./archives/logs")
CHECKPOINT_FILE = LOG_DIR / "checkpoint.json"		# file to store checkpoint data for resuming interrupted runs	

# Pattern to match files like res001.mp4, res002.mp4, etc. and extract the resolution number
RES_RE = re.compile(r"^res0*([0-9]+)\.mp4$")

"""
HELPER FUNCTION
"""
def human_bytes(value: int) -> str:
	"""Convert byte value to human-readable string with appropriate units.

	Args:
		value: Size in bytes
		
	Returns:
		Formatted string (e.g., '1.50 GB', '512.00 MB')
	"""
	units = ["B", "KB", "MB", "GB", "TB"]
	size = float(value)
	for unit in units:
		if size < 1024.0 or unit == units[-1]:
			return f"{size:.2f} {unit}"
		size /= 1024.0
	return f"{size:.2f} B"


def iter_source_files(source_root: Path, output_dir: Path) -> Iterator[Path]:
	"""Iterate through source directories and yield the highest-resolution res*.mp4 file from each directory.

	For every directory (at any depth) that contains res*.mp4 files matching the pattern res[digits].mp4,
	this generator yields the single file with the highest numeric resolution.

	Args:
		source_root: Root directory to search
		output_dir: Output archive directory to skip
		
	Yields:
		Path objects pointing to the highest resolution res*.mp4 file in each directory
	"""
	for entry in sorted(source_root.iterdir(), key=lambda p: (p.is_file(), p.name.lower())):
		if entry.resolve() == output_dir.resolve():
			continue
		if not entry.is_dir():		## ignore files in the root directory, only look for directories
			continue
		
		# Walk through all directories
		for dirpath, dirnames, filenames in os.walk(entry):
			dirnames.sort(key=str.lower)
			filenames.sort(key=str.lower)
			
			# Check if this directory contains any res*.mp4 files
			best_resolution_file: tuple[int, Path] | None = None
			for fname in filenames:
				match = RES_RE.match(fname)
				if match:
					resolution = int(match.group(1))
					file_path = Path(dirpath) / fname
					if best_resolution_file is None or resolution > best_resolution_file[0]:
						best_resolution_file = (resolution, file_path)
			
			# Only yield if this directory has at least one res*.mp4
			if best_resolution_file:
				yield best_resolution_file[1]
				
def setup_log_archive(log_dir: Path) -> logging.Logger:
    """Set up logging to both file and console."""
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / f"archive_log_{datetime.now().strftime('%Y-%B-%d_%H-%M-%S')}.txt"
    
    logger = logging.getLogger("archive")
    logger.setLevel(logging.INFO)
    
    # File handler
    file_handler = logging.FileHandler(log_file)
    file_handler.setLevel(logging.INFO)
    
    # Console handler
    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.INFO)
    
    # Formatter
    formatter = logging.Formatter('%(message)s')
    file_handler.setFormatter(formatter)
    console_handler.setFormatter(formatter)
    
    logger.addHandler(file_handler)
    logger.addHandler(console_handler)
    
    return logger

def load_checkpoint() -> dict:
    """Load checkpoint to resume from last successful archive."""
    if CHECKPOINT_FILE.exists():
        with open(CHECKPOINT_FILE, "r") as f:
            return json.load(f)
    return {"processed_chunks": []}

def save_checkpoint(checkpoint: dict):
    """Save checkpoint after successful archive creation."""
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    with open(CHECKPOINT_FILE, "w") as f:
        json.dump(checkpoint, f, indent=2)

"""CREATE ARCHIVES"""
def build_archive_chunks(source_root: Path, output_dir: Path) -> Iterator[tuple[list[Path], int]]:
	"""Group selected media files into chunks that do not exceed MAX_ARCHIVE_SIZE.

	Greedily packs files into chunks; if adding the next file would exceed the size limit,
	yields the current chunk and starts a new one.

	Args:
		source_root: Root directory containing source files
		output_dir: Output archive directory
		
	Yields:
		Tuples of (file_paths_list, total_size_in_bytes) for each chunk
	"""
	entries = []
	current_size = 0

	for entry in iter_source_files(source_root, output_dir):
		entry_size = entry.stat().st_size

		if entries and current_size + entry_size > MAX_ARCHIVE_SIZE:
			yield entries, current_size

			# Start a new chunk
			entries = []
			current_size = 0

		entries.append(entry)
		current_size += entry_size

	if entries:
		yield entries, current_size


def create_zip_archive(zip_path: Path, entries: list[Path], source_root: Path) -> int:
	"""Create a zip archive from a list of files.

	Archives files with directory structure preserved: each file is stored as
	'parent_folder/filename' (e.g., '3500/res1440.mp4').
	Uses ZIP_DEFLATED compression and allowZip64=True for large archives.

	Args:
		zip_path: Path where the zip file will be created
		entries: List of Path objects to include in the archive
		source_root: Root directory (used for path calculation, not currently used)
		
	Returns:
		Size of the created zip file in bytes
	"""
	zip_path.parent.mkdir(parents=True, exist_ok=True)

	with zipfile.ZipFile(zip_path, mode="w", compression=zipfile.ZIP_DEFLATED, allowZip64=True) as archive:
		for entry in entries:
			# Use the immediate parent folder name as the directory inside the ZIP, then the filename.
			# Example: .../"folder 1"/"3500"/"res1440.mp4" -> "3500/res1440.mp4"
			arcname = f"{entry.parent.name}/{entry.name}"
			archive.write(entry, arcname=arcname)

	return zip_path.stat().st_size


def parse_args():
	"""Parse and return command-line arguments.

	Returns:
		Namespace with all parsed arguments, including source and output directories
	"""
	parser = argparse.ArgumentParser(
		description="Create sequential zip archives from upload folder"
	)
	parser.add_argument(
		"--source",
		type=Path,
		default=SOURCE_ROOT,
		help="Source root to archive (defaults to /srv/www/elsaflow/htdocs/podcampus/uploads)",
	)
	parser.add_argument(
		"--output",
		type=Path,
		default=OUTPUT_DIR,
		help="Directory where zip files are written (defaults to archive folder inside current directory)",
	)
	return parser.parse_args()


def main() -> int:
	"""Main entry point: perform the archiving process.

	1. Parse command-line arguments
	2. Create log file for recording the process (load checkpoint if exists)
	3. Validate source directory exists
	4. Build archive chunks from source files
	5. Create zip archives for each chunk
	6. Report results

	Returns:
		Exit code (0 for success, 1 for error)
	"""

	## 1. Parse command-line arguments
	args = parse_args()
	#log_file = setup_log_archive(LOG_DIR)

	source_root = args.source.resolve()
	output_dir = args.output.resolve()

	## 2. Create log file for recording the process
	logger = setup_log_archive(LOG_DIR)

	## Load checkpoint to support resume
	checkpoint = load_checkpoint()
	processed = set(checkpoint.get("processed_chunks", []))
	if processed:
		logger.info(f"[INFO] Resuming from checkpoint. Already processed {len(processed)} chunk(s).")
	
	## 3. Validate source directory exists
	if not source_root.exists():
		logger.error(f"[ERROR] Source directory {source_root} does not exist.")
		return 1

	## 4. Build archive chunks from source files
	chunks = list(build_archive_chunks(source_root, output_dir))
	if not chunks:
		logger.info("[INFO] No files found to archive.")
		return 0
	logger.info(
		f"[INFO] Total chunk(s): {len(chunks)} | Remaining chunk(s): {len(chunks) - len(processed)}"
	)

	## 5. Create zip archives for each chunk
	for index, (entries, estimated_size) in enumerate(chunks, start=1):
		chunk_id = f"{entries[0].parent.name}-{entries[-1].parent.name}"
		if chunk_id in processed:
			logger.info(f"[SKIP] Chunk {index}/{len(chunks)}: {chunk_id} (already processed)")
			continue

		first_folder_name = entries[0].parent.name
		last_folder_name = entries[-1].parent.name
		archive_path = output_dir / f"{ARCHIVE_PREFIX}_{first_folder_name}-{last_folder_name}.zip"

		try:
			actual_size = create_zip_archive(archive_path, entries, source_root)
		except Exception as exc:
			logger.error(f"[ERROR] Failed chunk {index}/{len(chunks)} ({chunk_id}): {exc}")
			logger.info("[INFO] Run the script again to resume from the last successful chunk.")
			return 1

		## 6. Report results
		logger.info(f"[CREATE] {archive_path.name} from media file in following folder: {', '.join([entry.parent.name for entry in entries])} "
			f"(total size {human_bytes(estimated_size)}, archive size {human_bytes(actual_size)})"
		)

		if actual_size > MAX_ARCHIVE_SIZE:
			logger.warning(f"[WARN] Archive exceeds {human_bytes(MAX_ARCHIVE_SIZE)} by "
				f"{human_bytes(actual_size - MAX_ARCHIVE_SIZE)}"
			)

		processed.add(chunk_id)
		checkpoint["processed_chunks"] = sorted(processed)
		save_checkpoint(checkpoint)

	if CHECKPOINT_FILE.exists():
		CHECKPOINT_FILE.unlink()
		logger.info("[INFO] All chunks completed. Checkpoint cleared.")

	return 0

if __name__ == "__main__":
	raise SystemExit(main())