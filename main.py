"""Audio processing pipeline:

1. Download audio from YouTube URLs into downloaded/<video_id>/
2. Convert downloaded audio to WAV in converted/<video_id>/
3. Extract vocals using audio-separator in processed/<video_id>/

Requirements:
- Python packages: yt-dlp, audio-separator (see requirements.txt)
- System dependency: ffmpeg (e.g., brew install ffmpeg)
"""

import argparse
import os
import shutil
import subprocess
import sys
from typing import List, Optional, Tuple

try:
    from yt_dlp import YoutubeDL
    from yt_dlp.utils import DownloadError
except ImportError:
    print("Missing dependency 'yt-dlp'. Install with: pip install -r requirements.txt")
    sys.exit(1)

try:
    from audio_separator.separator import Separator
except ImportError:
    print("Missing dependency 'audio-separator'. Install with: pip install -r requirements.txt")
    sys.exit(1)

# Directory structure
URLS_FILE = "urls.txt"
DOWNLOADED_DIR = "downloaded"
CONVERTED_DIR = "converted"
PROCESSED_DIR = "processed"

def ensure_dirs() -> None:
    """Create required directories if they don't exist."""
    for d in [DOWNLOADED_DIR, CONVERTED_DIR, PROCESSED_DIR]:
        os.makedirs(d, exist_ok=True)

def read_urls(file_path: str = URLS_FILE) -> List[str]:
    """Read and return non-empty, non-comment lines from urls file."""
    if not os.path.exists(file_path):
        return []
    with open(file_path, "r", encoding="utf-8") as f:
        lines = [l.strip() for l in f.readlines()]
    return [l for l in lines if l and not l.startswith("#")]

def add_url_to_list(url: str, file_path: str = URLS_FILE) -> None:
    """Append URL to urls file if not already present."""
    urls = read_urls(file_path)
    if url.strip() in urls:
        print(f"URL already present in {file_path}")
        return
    with open(file_path, "a", encoding="utf-8") as f:
        f.write(url.strip() + "\n")
    print(f"Added URL to {file_path}: {url}")

def get_video_info(url: str) -> Tuple[str, Optional[str]]:
    """Return (id, title) for URL using yt-dlp."""
    with YoutubeDL({'quiet': True}) as ydl:
        info = ydl.extract_info(url, download=False)
    return info.get("id"), info.get("title")

def find_audio_file(base_dir: str, video_id: str) -> Optional[str]:
    """Find first audio file in <base_dir>/<video_id>/."""
    folder = os.path.join(base_dir, video_id)
    if not os.path.isdir(folder):
        return None
    for fname in os.listdir(folder):
        if fname.lower().endswith((".mp3", ".m4a", ".webm", ".wav", ".aac", ".opus", ".flac")):
            return os.path.join(folder, fname)
    return None

def is_downloaded(video_id: str) -> bool:
    """Check if video_id exists in downloaded directory."""
    return find_audio_file(DOWNLOADED_DIR, video_id) is not None

def is_converted(video_id: str) -> bool:
    """Check if video_id has been converted to WAV."""
    return find_audio_file(CONVERTED_DIR, video_id) is not None

def is_processed(video_id: str) -> bool:
    """Check if video_id has completed vocal separation."""
    processed_dir = os.path.join(PROCESSED_DIR, video_id)
    if not os.path.isdir(processed_dir):
        return False
    
    # Find the original WAV file first
    orig_wav = None
    vocals_wav = None
    instrumental_wav = None
    
    for fname in os.listdir(processed_dir):
        if not fname.lower().endswith('.wav'):
            continue
            
        # Original file has just the video ID
        if fname.startswith(video_id) and '(' not in fname:
            orig_wav = fname
        # Vocals file contains "(Vocals)" in the name
        elif "(Vocals)" in fname:
            vocals_wav = fname
        # Instrumental file contains "(Instrumental)" in the name
        elif "(Instrumental)" in fname:
            instrumental_wav = fname
    
    # Check for required files:
    # 1. Original WAV
    # 2. Vocals file
    # 3. Instrumental file (optional but typically present)
    if not orig_wav or not vocals_wav:
        missing = []
        if not orig_wav:
            missing.append("original WAV")
        if not vocals_wav:
            missing.append("vocals WAV")
        print(f"Missing required files for {video_id}: {', '.join(missing)}")
        return False
    
    return True

def download_audio_for_url(url: str) -> Optional[str]:
    """Download audio into DOWNLOADED_DIR/<id>/ and return file path."""
    try:
        with YoutubeDL({'quiet': True}) as ydl:
            info = ydl.extract_info(url, download=False)
        video_id = info.get("id")
        if not video_id:
            print(f"Could not get video ID for {url}")
            return None
    except Exception as e:
        print(f"Failed to get info for URL {url}: {e}")
        return None

    dest_folder = os.path.join(DOWNLOADED_DIR, video_id)
    os.makedirs(dest_folder, exist_ok=True)

    if is_downloaded(video_id):
        print(f"Already downloaded: {video_id}")
        return find_audio_file(DOWNLOADED_DIR, video_id)

    outtmpl = os.path.join(dest_folder, "%(id)s.%(ext)s")
    ydl_opts = {
        'format': 'bestaudio/best',
        'outtmpl': outtmpl,
        'quiet': False,
        'no_warnings': True,
    }

    try:
        with YoutubeDL(ydl_opts) as ydl:
            print(f"Downloading {url} -> {dest_folder}")
            ydl.download([url])
    except Exception as e:
        print(f"Download failed for {url}: {e}")
        return None

    return find_audio_file(DOWNLOADED_DIR, video_id)

def convert_to_wav(input_path: str, video_id: str) -> Optional[str]:
    """Convert audio to WAV in converted/<video_id>/ using ffmpeg."""
    if not os.path.exists(input_path):
        return None

    out_dir = os.path.join(CONVERTED_DIR, video_id)
    os.makedirs(out_dir, exist_ok=True)

    # Use same name but .wav extension
    base = os.path.splitext(os.path.basename(input_path))[0]
    out_path = os.path.join(out_dir, f"{base}.wav")

    if os.path.exists(out_path):
        print(f"WAV already exists: {out_path}")
        return out_path

    try:
        print(f"Converting to WAV: {input_path} -> {out_path}")
        subprocess.run([
            "ffmpeg", "-i", input_path,
            "-acodec", "pcm_s16le",  # Standard WAV format
            "-ar", "48000",  # 48kHz sample rate
            "-ac", "1",      # Mono (single channel)
            "-y",            # Overwrite output
            "-hide_banner", "-loglevel", "error",
            out_path
        ], check=True)
        return out_path
    except subprocess.CalledProcessError as e:
        print(f"FFmpeg conversion failed: {e}")
        return None
    except Exception as e:
        print(f"Conversion error: {e}")
        return None

def separate_vocals(wav_path: str, video_id: str) -> bool:
    """Use audio-separator to extract vocals, save in processed/<video_id>/."""
    if not os.path.exists(wav_path):
        return False

    out_dir = os.path.join(PROCESSED_DIR, video_id)
    os.makedirs(out_dir, exist_ok=True)

    # First copy the original WAV file
    orig_wav = os.path.join(out_dir, os.path.basename(wav_path))
    try:
        shutil.copy2(wav_path, orig_wav)
    except Exception as e:
        print(f"Failed to copy WAV to processed dir: {e}")
        return False

    # Check if already processed by looking for vocals file pattern
    if any("(Vocals)" in f for f in os.listdir(out_dir) if f.endswith('.wav')):
        print(f"Vocals already extracted in {out_dir}")
        return True

    try:
        print(f"Extracting vocals: {wav_path}")
        separator = Separator(
            output_dir=out_dir,
            output_format="WAV"
        )
        separator.load_model("UVR-MDX-NET-Inst_HQ_3.onnx")
        output_files = separator.separate(wav_path)
        
        # Verify a vocals file was created
        if not any("(Vocals)" in f for f in os.listdir(out_dir) if f.endswith('.wav')):
            print(f"Expected vocals file not found in {out_dir}")
            return False
            
        print(f"Vocal separation complete: {output_files}")
        return True
    except Exception as e:
        print(f"Vocal separation failed: {e}")
        return False

def process_all_from_urls(urls_file: str = URLS_FILE) -> None:
    """Run the full pipeline: download -> convert -> separate."""
    ensure_dirs()
    urls = read_urls(urls_file)
    print(f"Found {len(urls)} URLs in {urls_file}")

    for url in urls:
        try:
            vid_id, _ = get_video_info(url)
            if not vid_id:
                print(f"Skipping URL (no id): {url}")
                continue

            # Check if fully processed
            if is_processed(vid_id):
                print(f"Already fully processed: {vid_id}")
                continue

            # Step 1: Download if needed
            downloaded_path = find_audio_file(DOWNLOADED_DIR, vid_id)
            if not downloaded_path:
                print(f"Need to download: {vid_id}")
                downloaded_path = download_audio_for_url(url)
            if not downloaded_path:
                print(f"Download failed for {url}")
                continue

            # Step 2: Convert to WAV if needed
            wav_path = find_audio_file(CONVERTED_DIR, vid_id)
            if not wav_path:
                print(f"Need to convert to WAV: {vid_id}")
                wav_path = convert_to_wav(downloaded_path, vid_id)
            if not wav_path:
                print(f"WAV conversion failed for {downloaded_path}")
                continue

            # Step 3: Extract vocals if needed
            if is_processed(vid_id):
                print(f"Vocals already extracted for {vid_id}")
            elif separate_vocals(wav_path, vid_id):
                print(f"Processing complete for {vid_id}")
            else:
                print(f"Vocal separation failed for {vid_id}")

        except Exception as e:
            print(f"Error processing {url}: {e}")
            continue

def main() -> None:
    parser = argparse.ArgumentParser(
        description='Download audio from YouTube URLs and extract vocals'
    )
    parser.add_argument(
        'url', 
        nargs='?',  # Makes the URL optional
        help='YouTube video URL to process (optional)'
    )
    parser.add_argument(
        '--urls-file',
        default=URLS_FILE,
        help='Path to URLs file (default: urls.txt)'
    )
    args = parser.parse_args()

    if args.url:  # Only add URL if one was provided
        add_url_to_list(args.url, args.urls_file)
    
    # Always process all URLs in the file
    process_all_from_urls(args.urls_file)

if __name__ == '__main__':
    main()