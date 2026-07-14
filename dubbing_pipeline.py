"""
Auto Video Dubber - English to Ukrainian
Translates and dubs English video to Ukrainian using AI.
Supports local files and YouTube URLs.
"""

import os
import re
import glob
import subprocess
import wave
import time

from dotenv import load_dotenv
load_dotenv()

from google import genai
from google.genai import types

import imageio_ffmpeg
ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()

# --- Config ---
PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))
TEMP_DIR = os.path.join(PROJECT_DIR, "temp_dubbing")
SAMPLE_RATE = 44100
CHUNK_TIME_SEC = 600  # 10 minutes


def is_youtube_url(path):
    """Check if the given string is a YouTube URL."""
    return bool(re.match(
        r'(https?://)?(www\.)?(youtube\.com|youtu\.be)/.+', path
    ))


def download_youtube(url):
    """Download YouTube video using yt-dlp. Returns path to downloaded file."""
    output_template = os.path.join(PROJECT_DIR, "%(title)s.%(ext)s")
    
    print("  Downloading YouTube video...")
    result = subprocess.run([
        "yt-dlp",
        "-f", "bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best",
        "--merge-output-format", "mp4",
        "-o", output_template,
        "--print", "after_move:filepath",
        "--no-playlist",
        url
    ], capture_output=True, text=True, check=True)
    
    downloaded_path = result.stdout.strip().split('\n')[-1]
    print(f"  Downloaded: {downloaded_path}")
    return downloaded_path


def get_duration(filepath):
    """Get audio duration via ffmpeg."""
    tmp = filepath + ".dur.wav"
    subprocess.run([ffmpeg_exe, "-y", "-i", filepath, "-ar", "8000",
                    "-ac", "1", "-sample_fmt", "s16", tmp],
                   capture_output=True)
    with wave.open(tmp, 'r') as wf:
        dur = wf.getnframes() / float(wf.getframerate())
    if os.path.exists(tmp):
        os.remove(tmp)
    return dur


def apply_atempo(input_file, output_file, speed_factor):
    """Apply uniform speed change. atempo range [0.5, 100], chain for >2x."""
    filters = []
    remaining = speed_factor
    while remaining > 2.0:
        filters.append("atempo=2.0")
        remaining /= 2.0
    if remaining < 0.5:
        remaining = 0.5
    filters.append(f"atempo={remaining:.4f}")
    filter_str = ",".join(filters)

    subprocess.run([ffmpeg_exe, "-y", "-i", input_file,
                    "-filter:a", filter_str,
                    "-ar", str(SAMPLE_RATE), "-ac", "1",
                    "-sample_fmt", "s16", output_file],
                   capture_output=True, check=True)


def pad_audio(input_file, output_file, target_duration):
    """Pad audio with silence to exactly target_duration."""
    subprocess.run([ffmpeg_exe, "-y", "-i", input_file,
                    "-filter_complex", f"apad,atrim=0:{target_duration}",
                    "-ar", str(SAMPLE_RATE), "-ac", "1",
                    "-sample_fmt", "s16", output_file],
                   capture_output=True, check=True)


def generate_edge_tts(text, output_wav_path):
    """Generate TTS for a large text by splitting into smaller chunks."""
    MAX_CHUNK = 1500
    chunks = []
    words = text.split()
    current_chunk = []
    current_len = 0

    for word in words:
        if current_len + len(word) + 1 > MAX_CHUNK:
            chunks.append(" ".join(current_chunk))
            current_chunk = [word]
            current_len = len(word)
        else:
            current_chunk.append(word)
            current_len += len(word) + 1

    if current_chunk:
        chunks.append(" ".join(current_chunk))

    chunk_files = []
    for i, chunk_text in enumerate(chunks):
        if not chunk_text.strip():
            continue
        chunk_mp3 = output_wav_path + f".{i}.mp3"
        text_file = output_wav_path + f".{i}.txt"

        with open(text_file, "w", encoding="utf-8") as f:
            f.write(chunk_text)

        subprocess.run([
            "edge-tts",
            "--voice", "uk-UA-OstapNeural",
            "--file", text_file,
            "--write-media", chunk_mp3
        ], check=True, capture_output=True)

        if os.path.exists(chunk_mp3) and os.path.getsize(chunk_mp3) > 0:
            chunk_files.append(chunk_mp3)

        os.remove(text_file)

    if not chunk_files:
        subprocess.run([ffmpeg_exe, "-y", "-f", "lavfi", "-i",
                        "anullsrc=r=44100:cl=mono", "-t", "1",
                        output_wav_path], check=True, capture_output=True)
        return

    concat_list = output_wav_path + ".list.txt"
    with open(concat_list, "w", encoding="utf-8") as f:
        for cf in chunk_files:
            f.write(f"file '{os.path.basename(cf)}'\n")

    subprocess.run([ffmpeg_exe, "-y", "-f", "concat", "-safe", "0",
                    "-i", concat_list, "-ar", str(SAMPLE_RATE), "-ac", "1",
                    "-sample_fmt", "s16", output_wav_path],
                   cwd=os.path.dirname(output_wav_path),
                   capture_output=True, check=True)

    os.remove(concat_list)
    for cf in chunk_files:
        os.remove(cf)


def main():
    print("=" * 60)
    print("  AUTO VIDEO DUBBER (English -> Ukrainian)")
    print("=" * 60)
    user_input = input("\nPath to local video file OR YouTube URL:\n> ").strip().strip('"')

    if not user_input:
        print("Error: nothing entered.")
        return

    # --- Determine source ---
    if is_youtube_url(user_input):
        print("\n[YouTube detected]")
        video_file = download_youtube(user_input)
    else:
        video_file = user_input
        if not os.path.isfile(video_file):
            print(f"Error: file not found: {video_file}")
            return

    # --- Setup paths ---
    os.makedirs(TEMP_DIR, exist_ok=True)
    base_name = os.path.splitext(os.path.basename(video_file))[0]
    final_video = os.path.join(PROJECT_DIR, f"{base_name}_dubbed.mp4")
    extracted_audio = os.path.join(TEMP_DIR, "extracted_audio.wav")
    full_tts_track = os.path.join(TEMP_DIR, "full_tts_track.wav")
    final_audio = os.path.join(TEMP_DIR, "final_dubbed.wav")

    # --- Pipeline ---
    print("\n" + "=" * 60)
    print("1: Extracting audio...")
    subprocess.run([ffmpeg_exe, "-y", "-i", video_file,
                    "-ar", str(SAMPLE_RATE), "-ac", "1",
                    "-sample_fmt", "s16", extracted_audio], check=True)

    print("2: Segmenting audio into 10-minute chunks...")
    for f in glob.glob(os.path.join(TEMP_DIR, "chunk_orig_*.wav")):
        os.remove(f)

    subprocess.run([ffmpeg_exe, "-y", "-i", extracted_audio,
                    "-f", "segment", "-segment_time", str(CHUNK_TIME_SEC),
                    "-c", "copy",
                    os.path.join(TEMP_DIR, "chunk_orig_%03d.wav")], check=True)

    chunk_files = sorted(glob.glob(os.path.join(TEMP_DIR, "chunk_orig_*.wav")))
    print(f"   Created {len(chunk_files)} chunks.")

    client = genai.Client()
    adjusted_tts_chunks = []

    print("3: Processing each chunk (Translate -> TTS -> Adjust)...")
    for i, chunk_file in enumerate(chunk_files):
        print(f"\n--- Chunk {i+1}/{len(chunk_files)} ---")
        chunk_dur = get_duration(chunk_file)
        print(f"  Duration: {chunk_dur:.1f}s")

        print("  Uploading to Gemini...")
        uploaded_file = client.files.upload(file=chunk_file)

        print("  Translating...")
        prompt = """Prosluhaj ce audio. Pereklady joho na ukrainsku movu.
Poverny LYSHE ukrainskyj pereklad jak sutsilnyj tekst.
Zroby MAKSYMALNO TOCHNYJ, DOSLIVNYJ TA POVNYJ pereklad usjoho, scho hovorytysja. Ne skorochuj i ne propuskaj detali.
Ne dodavaj poznachok chy tajmkodiv. Poverny tilky chystyj tekst perekladu."""

        try:
            response = client.models.generate_content(
                model='gemini-flash-lite-latest',
                contents=[uploaded_file, prompt]
            )
            text = response.text.strip() if response.text else "Переклад не згенеровано."
        except Exception as e:
            print(f"  [!] Error: {e}")
            text = "Переклад цього фрагмента не вдався."

        print(f"  Translation: {len(text)} chars")

        client.files.delete(name=uploaded_file.name)

        print("  Generating TTS...")
        tts_wav = os.path.join(TEMP_DIR, f"chunk_tts_{i}.wav")
        generate_edge_tts(text, tts_wav)

        tts_dur = get_duration(tts_wav)
        tts_adjusted = os.path.join(TEMP_DIR, f"chunk_tts_adj_{i}.wav")

        if tts_dur > chunk_dur:
            speed_factor = tts_dur / chunk_dur
            print(f"  TTS: {tts_dur:.1f}s -> {chunk_dur:.1f}s (x{speed_factor:.2f})")
            apply_atempo(tts_wav, tts_adjusted, speed_factor)
        else:
            print(f"  TTS: {tts_dur:.1f}s -> {chunk_dur:.1f}s (padding)")
            pad_audio(tts_wav, tts_adjusted, chunk_dur)

        adjusted_tts_chunks.append(tts_adjusted)

        print("  Waiting 15s (API cooldown)...")
        time.sleep(15)

    print("\n" + "=" * 60)
    print("4: Concatenating TTS chunks...")
    concat_list = os.path.join(TEMP_DIR, "concat_tts_full.txt")
    with open(concat_list, "w", encoding="utf-8") as f:
        for c in adjusted_tts_chunks:
            f.write(f"file '{os.path.basename(c)}'\n")

    subprocess.run([ffmpeg_exe, "-y", "-f", "concat", "-safe", "0",
                    "-i", concat_list, "-c", "copy", full_tts_track],
                   cwd=TEMP_DIR, capture_output=True, check=True)

    print("5: Mixing with original audio (15%)...")
    subprocess.run([
        ffmpeg_exe, "-y",
        "-i", extracted_audio,
        "-i", full_tts_track,
        "-filter_complex",
        "[0:a]volume=0.15[bg];[1:a]volume=1.0[fg];[bg][fg]amix=inputs=2:duration=first:dropout_transition=0:weights=1 1[out]",
        "-map", "[out]",
        "-ar", str(SAMPLE_RATE),
        final_audio
    ], check=True)

    print("6: Merging with video...")
    subprocess.run([
        ffmpeg_exe, "-y",
        "-i", video_file,
        "-i", final_audio,
        "-c:v", "copy",
        "-map", "0:v:0", "-map", "1:a:0",
        "-shortest",
        final_video
    ], check=True)

    print("=" * 60)
    print(f"DONE! Saved: {final_video}")


if __name__ == "__main__":
    main()
