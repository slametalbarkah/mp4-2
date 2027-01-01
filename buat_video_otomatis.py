from icrawler.builtin import BingImageCrawler
from moviepy import ImageClip, AudioFileClip, concatenate_videoclips, vfx
from PIL import Image, ImageFilter, ImageDraw, ImageFont, ImageOps
import numpy as np
import os
import re
import shutil
import glob
import time

# ==========================================
# KONFIGURASI UTAMA
# ==========================================
KEYWORD_FILE = "keyword.txt"
TEMP_DIR = "temp_gambar"
OUTPUT_DIR = "output_videos"
JUMLAH_GAMBAR = 10
DURASI_PER_GAMBAR = 3.0       # detik
FPS = 30
TARGET_W = 1080
TARGET_H = 1920

# Mode tampilan gambar:
# - "blur_bg" : gambar utuh di tengah + latar belakang blur (cocok untuk produk/Shopee/buku/batik)
# - "cover"   : gambar memenuhi layar penuh 9:16 (crop otomatis dari tengah)
FIT_MODE = "blur_bg"

# Filter & kualitas gambar
MIN_WIDTH = 400               # abaikan thumbnail kecil/buram
MIN_HEIGHT = 400
CRAWL_DELAY_SEC = 1.0         # jeda antar keyword agar lebih aman dari rate-limit

# Fitur tambahan
SKIP_EXISTING = True          # lewati keyword yang videonya sudah ada (bisa resume)
USE_CROSSFADE = True          # transisi halus antar gambar
TRANSITION_SEC = 0.4          # durasi transisi crossfade (detik)
SHOW_TITLE = False            # ubah ke True jika ingin menampilkan teks keyword di bagian atas
BGM_FILE = ""                 # contoh: "musik.mp3" (kosongkan jika tanpa musik)
BGM_VOLUME = 0.18             # volume musik latar (0.0 - 1.0)
FONT_PATH = ""                # opsional: path file .ttf (kosong = otomatis pakai font default)


def bersihkan_folder(folder):
    if os.path.exists(folder):
        shutil.rmtree(folder, ignore_errors=True)
    os.makedirs(folder, exist_ok=True)


def buat_nama_aman(keyword):
    nama = re.sub(r"[^a-zA-Z0-9]+", "_", keyword.strip().lower()).strip("_")
    return nama or "video"


def ambil_daftar_gambar(folder):
    ekstensi = ("*.jpg", "*.jpeg", "*.png", "*.webp")
    hasil = []
    for ext in ekstensi:
        hasil.extend(glob.glob(os.path.join(folder, ext)))
    return sorted(set(hasil))


def muat_font(ukuran=52):
    kandidat = [
        FONT_PATH,
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
        "C:/Windows/Fonts/segoeuib.ttf",
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    ]
    for path in kandidat:
        if path and os.path.exists(path):
            try:
                return ImageFont.truetype(path, ukuran)
            except Exception:
                pass
    return ImageFont.load_default()


def gambar_judul(kanvas, teks):
    draw = ImageDraw.Draw(kanvas, "RGBA")
    judul = teks.strip().upper()
    font = muat_font(54)
    bbox = draw.textbbox((0, 0), judul, font=font)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]

    pad_x, pad_y = 40, 22
    box_w = min(tw + pad_x * 2, TARGET_W - 80)
    box_h = th + pad_y * 2
    x0 = (TARGET_W - box_w) // 2
    y0 = 130
    draw.rounded_rectangle(
        [x0, y0, x0 + box_w, y0 + box_h],
        radius=28,
        fill=(18, 18, 20, 195),
    )
    tx = (TARGET_W - tw) // 2
    ty = y0 + (box_h - th) // 2 - bbox[1]
    draw.text((tx, ty), judul, font=font, fill=(255, 255, 255, 255))
    return kanvas


def siapkan_frame(img_path, keyword=""):
    """Validasi gambar lalu konversi ke kanvas RGB 1080x1920."""
    with Image.open(img_path) as raw:
        raw = ImageOps.exif_transpose(raw).convert("RGB")
        w, h = raw.size
        if w < MIN_WIDTH or h < MIN_HEIGHT:
            return None

        if FIT_MODE == "cover":
            # Cover scaling aman: menjamin lebar >= TARGET_W dan tinggi >= TARGET_H
            skala = max(TARGET_W / w, TARGET_H / h)
            nw, nh = int(round(w * skala)), int(round(h * skala))
            resized = raw.resize((nw, nh), Image.Resampling.LANCZOS)
            left = (nw - TARGET_W) // 2
            top = (nh - TARGET_H) // 2
            kanvas = resized.crop((left, top, left + TARGET_W, top + TARGET_H))
        else:
            # Latar belakang blur memenuhi 9:16
            bg_skala = max(TARGET_W / w, TARGET_H / h)
            bg_w, bg_h = int(round(w * bg_skala)), int(round(h * bg_skala))
            bg = raw.resize((bg_w, bg_h), Image.Resampling.LANCZOS)
            bg_left = (bg_w - TARGET_W) // 2
            bg_top = (bg_h - TARGET_H) // 2
            kanvas = bg.crop((bg_left, bg_top, bg_left + TARGET_W, bg_top + TARGET_H))
            kanvas = kanvas.filter(ImageFilter.GaussianBlur(radius=28))

            # Gelapkan sedikit agar foto utama lebih menonjol
            gelap = Image.new("RGB", (TARGET_W, TARGET_H), (0, 0, 0))
            kanvas = Image.blend(kanvas, gelap, alpha=0.22)

            # Tempel gambar utama secara utuh (contain)
            fg_skala = min(TARGET_W / w, TARGET_H / h)
            fg_w, fg_h = int(round(w * fg_skala)), int(round(h * fg_skala))
            fg = raw.resize((fg_w, fg_h), Image.Resampling.LANCZOS)
            pos_x = (TARGET_W - fg_w) // 2
            pos_y = (TARGET_H - fg_h) // 2
            kanvas.paste(fg, (pos_x, pos_y))

        if SHOW_TITLE and keyword:
            kanvas = gambar_judul(kanvas, keyword)

        return np.array(kanvas)


def pasang_bgm(video_final):
    if not BGM_FILE or not os.path.exists(BGM_FILE):
        return video_final, None

    audio = AudioFileClip(BGM_FILE)
    durasi = video_final.duration
    if audio.duration >= durasi:
        audio = audio.subclipped(0, durasi)
    else:
        audio = audio.with_effects([vfx.AudioLoop(duration=durasi)])

    audio = audio.with_effects([
        vfx.MultiplyVolume(BGM_VOLUME),
        vfx.AudioFadeOut(min(1.5, durasi / 4)),
    ])
    return video_final.with_audio(audio), audio


def buat_video():
    if not os.path.exists(KEYWORD_FILE):
        print(f"File '{KEYWORD_FILE}' tidak ditemukan!")
        return

    with open(KEYWORD_FILE, "r", encoding="utf-8") as f:
        daftar_keyword = [line.strip() for line in f if line.strip()]

    if not daftar_keyword:
        print("Daftar kata kunci kosong.")
        return

    os.makedirs(OUTPUT_DIR, exist_ok=True)
    os.makedirs(TEMP_DIR, exist_ok=True)

    berhasil, dilewati, gagal = 0, 0, []
    total = len(daftar_keyword)

    for i, keyword in enumerate(daftar_keyword, start=1):
        nama_aman = buat_nama_aman(keyword)
        output_video = os.path.join(OUTPUT_DIR, f"video_{nama_aman}.mp4")

        if SKIP_EXISTING and os.path.exists(output_video):
            print(f"[{i}/{total}] Lewati (sudah ada): {output_video}")
            dilewati += 1
            continue

        print(f"\n[{i}/{total}] Mencari gambar untuk: '{keyword}'")
        folder_keyword = os.path.join(TEMP_DIR, f"kw_{i}_{nama_aman[:20]}")
        bersihkan_folder(folder_keyword)

        clips = []
        video_final = None
        audio_bgm = None

        try:
            crawler = BingImageCrawler(storage={"root_dir": folder_keyword})
            crawler.crawl(
                keyword=keyword,
                max_num=JUMLAH_GAMBAR,
                min_size=(MIN_WIDTH, MIN_HEIGHT),
            )

            daftar_gambar = ambil_daftar_gambar(folder_keyword)
            if not daftar_gambar:
                print(f"   Gagal mengunduh gambar untuk '{keyword}'.")
                gagal.append(keyword)
                continue

            print(f"   Ditemukan {len(daftar_gambar)} file gambar, memproses...")

            for img_path in daftar_gambar:
                try:
                    frame = siapkan_frame(img_path, keyword=keyword)
                    if frame is None:
                        continue

                    clip = ImageClip(frame).with_duration(DURASI_PER_GAMBAR)
                    if USE_CROSSFADE and clips:
                        clip = clip.with_effects([vfx.CrossFadeIn(TRANSITION_SEC)])
                    clips.append(clip)
                except Exception as err:
                    print(f"   Lewati gambar rusak ({os.path.basename(img_path)}): {err}")

            if not clips:
                print(f"   Tidak ada gambar valid untuk '{keyword}'.")
                gagal.append(keyword)
                continue

            padding = -TRANSITION_SEC if (USE_CROSSFADE and len(clips) > 1) else 0
            video_final = concatenate_videoclips(clips, method="compose", padding=padding)
            video_final, audio_bgm = pasang_bgm(video_final)

            video_final.write_videofile(
                output_video,
                fps=FPS,
                codec="libx264",
                audio_codec="aac" if audio_bgm else None,
                ffmpeg_params=["-pix_fmt", "yuv420p", "-movflags", "+faststart"],
                logger=None,
            )
            print(f"   Selesai ({len(clips)} gambar): {output_video}")
            berhasil += 1

        except Exception as err:
            print(f"   Error pada '{keyword}': {err}")
            gagal.append(keyword)

        finally:
            for c in clips:
                try:
                    c.close()
                except Exception:
                    pass
            if audio_bgm is not None:
                try:
                    audio_bgm.close()
                except Exception:
                    pass
            if video_final is not None:
                try:
                    video_final.close()
                except Exception:
                    pass
            if os.path.exists(folder_keyword):
                shutil.rmtree(folder_keyword, ignore_errors=True)

        if i < total and CRAWL_DELAY_SEC > 0:
            time.sleep(CRAWL_DELAY_SEC)

    print("\n==========================================")
    print("RINGKASAN PROSES")
    print(f"Berhasil : {berhasil}")
    print(f"Dilewati : {dilewati}")
    print(f"Gagal    : {len(gagal)}")
    if gagal:
        print("Keyword gagal:", ", ".join(gagal))
    print("==========================================")


if __name__ == "__main__":
    buat_video()
