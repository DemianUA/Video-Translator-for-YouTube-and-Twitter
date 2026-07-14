"""
Dubbing Pipeline v5 - FULL VIDEO PROCESSING (Exact Translation & Proper Padding)
"""

import os
import glob
import subprocess
import wave
import json

from dotenv import load_dotenv
load_dotenv()

from google import genai
from google.genai import types

import imageio_ffmpeg
ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()

# --- Config ---
VIDEO_FILE = r"D:\Scripts\Video\Agent.mp4"
TEMP_DIR = r"C:\Users\User\.gemini\antigravity\scratch"
EXTRACTED_AUDIO = os.path.join(TEMP_DIR, "extracted_audio.wav")
FULL_TTS_TRACK = os.path.join(TEMP_DIR, "full_tts_track.wav")
FINAL_AUDIO = os.path.join(TEMP_DIR, "final_dubbed.wav")
FINAL_VIDEO = os.path.splitext(VIDEO_FILE)[0] + "_dubbed.mp4"

SAMPLE_RATE = 44100
CHUNK_TIME_SEC = 600  # 10 minutes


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
    """Generate TTS for a large text by splitting into smaller chunks to avoid edge-tts errors."""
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
        # Create empty wav
        subprocess.run([ffmpeg_exe, "-y", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono", "-t", "1", output_wav_path], check=True, capture_output=True)
        return

    # Concat
    concat_list = output_wav_path + ".list.txt"
    with open(concat_list, "w", encoding="utf-8") as f:
        for cf in chunk_files:
            f.write(f"file '{os.path.basename(cf)}'\n")

    subprocess.run([ffmpeg_exe, "-y", "-f", "concat", "-safe", "0",
                    "-i", concat_list, "-ar", str(SAMPLE_RATE), "-ac", "1",
                    "-sample_fmt", "s16", output_wav_path],
                   cwd=os.path.dirname(output_wav_path), capture_output=True, check=True)

    # Cleanup
    os.remove(concat_list)
    for cf in chunk_files:
        os.remove(cf)


def main():
    print("=" * 60)
    print("1: Extracting full audio...")
    subprocess.run([ffmpeg_exe, "-y", "-i", VIDEO_FILE, 
                    "-ar", str(SAMPLE_RATE), "-ac", "1",
                    "-sample_fmt", "s16", EXTRACTED_AUDIO], check=True)
    
    print("2: Segmenting audio into 10-minute chunks...")
    # clean old chunks
    for f in glob.glob(os.path.join(TEMP_DIR, "chunk_orig_*.wav")):
        os.remove(f)
        
    subprocess.run([ffmpeg_exe, "-y", "-i", EXTRACTED_AUDIO, 
                    "-f", "segment", "-segment_time", str(CHUNK_TIME_SEC), 
                    "-c", "copy", os.path.join(TEMP_DIR, "chunk_orig_%03d.wav")], check=True)
    
    chunk_files = sorted(glob.glob(os.path.join(TEMP_DIR, "chunk_orig_*.wav")))
    print(f"   Created {len(chunk_files)} chunks.")
    
    client = genai.Client()
    adjusted_tts_chunks = []
    
    print("3: Processing each chunk (Translate -> TTS -> Pad/Speed)...")
    for i, chunk_file in enumerate(chunk_files):
        print(f"\n--- Processing Chunk {i+1}/{len(chunk_files)} ---")
        chunk_dur = get_duration(chunk_file)
        print(f"  Duration: {chunk_dur:.1f}s")
        
        # 3.1: Upload
        print("  Uploading to Gemini...")
        uploaded_file = client.files.upload(file=chunk_file)
        
        # 3.2: Translate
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
            text = response.text.strip() if response.text else "Переклад не згенеровано (можливо, помилка моделі)."
        except Exception as e:
            print(f"  [!] Error generating translation: {e}")
            text = "Переклад цього фрагмента не вдався через технічну помилку."
            
        print(f"  Translation length: {len(text)} chars")
        
        # 3.3: Delete uploaded file
        client.files.delete(name=uploaded_file.name)
        
        # 3.4: TTS
        print("  Generating TTS...")
        tts_wav = os.path.join(TEMP_DIR, f"chunk_tts_{i}.wav")
        generate_edge_tts(text, tts_wav)
        
        # 3.5: Adjust Speed or Pad
        tts_dur = get_duration(tts_wav)
        tts_adjusted = os.path.join(TEMP_DIR, f"chunk_tts_adj_{i}.wav")
        
        if tts_dur > chunk_dur:
            speed_factor = tts_dur / chunk_dur
            print(f"  TTS duration: {tts_dur:.1f}s | Target: {chunk_dur:.1f}s | Too long, speeding up x{speed_factor:.2f}")
            apply_atempo(tts_wav, tts_adjusted, speed_factor)
        else:
            print(f"  TTS duration: {tts_dur:.1f}s | Target: {chunk_dur:.1f}s | Shorter, padding with silence")
            pad_audio(tts_wav, tts_adjusted, chunk_dur)
            
        adjusted_tts_chunks.append(tts_adjusted)
        
        import time
        print("  Sleeping 15 seconds to avoid API limits...")
        time.sleep(15)
        
    print("=" * 60)
    print("4: Concatenating all TTS chunks...")
    concat_list = os.path.join(TEMP_DIR, "concat_tts_full.txt")
    with open(concat_list, "w", encoding="utf-8") as f:
        for c in adjusted_tts_chunks:
            f.write(f"file '{os.path.basename(c)}'\n")
            
    subprocess.run([ffmpeg_exe, "-y", "-f", "concat", "-safe", "0",
                    "-i", concat_list, "-c", "copy", FULL_TTS_TRACK],
                   cwd=TEMP_DIR, capture_output=True, check=True)
                   
    print("5: Mixing with original audio (15%)...")
    subprocess.run([
        ffmpeg_exe, "-y",
        "-i", EXTRACTED_AUDIO,
        "-i", FULL_TTS_TRACK,
        "-filter_complex",
        "[0:a]volume=0.15[bg];[1:a]volume=1.0[fg];[bg][fg]amix=inputs=2:duration=first:dropout_transition=0:weights=1 1[out]",
        "-map", "[out]",
        "-ar", str(SAMPLE_RATE),
        FINAL_AUDIO
    ], check=True)
    
    print("6: Merging with video...")
    subprocess.run([
        ffmpeg_exe, "-y",
        "-i", VIDEO_FILE,
        "-i", FINAL_AUDIO,
        "-c:v", "copy",
        "-map", "0:v:0", "-map", "1:a:0",
        "-shortest",
        FINAL_VIDEO
    ], check=True)
    
    print("=" * 60)
    print(f"DONE! Full video saved to: {FINAL_VIDEO}")


if __name__ == "__main__":
    main()
